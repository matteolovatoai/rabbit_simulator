"""L'aiutante: ogni 5 giorni (40 passi) sceglie UN'azione per far crescere i conigli
e portarli in tutta la mappa.

L'aiutante guarda il mondo e decide dove serve aiuto. Non crea erba: ha
crea_acqua (fiume o lago), perché vicino all'acqua l'erba ricresce in fretta
(azioni.ricrescita_riva), e il meteo pioggia o normale, in una regione sola
(strumenti.STRUMENTI_AIUTANTE). L'acqua annega i conigli che ci sono sopra.

Cinque aiutanti, tutti con la stessa firma `aiutante(world, memoria) -> [chiamata]`:

- nessuno   non fa niente (il pavimento)
- a_caso    azione e regione a caso fra quelle ammesse
- regole    la baseline: se c'è inverno o siccità dove ci sono conigli, meteo
            normale nella più popolata di quelle regioni; un fiume nella più
            popolata, se non ha acqua; una tana nella regione abitata, in
            inverno o a 5 giorni dall'inverno, con più conigli senza posto in
            tana; letargo nella regione abitata in inverno più popolata;
            con almeno 30 conigli e più del 60% in una regione, un portale da
            lì verso la regione con acqua e più erba; altrimenti un fiume
            nella regione più popolata senza acqua; se hanno tutte acqua,
            pioggia nella più popolata
- llm       un LLM (Groq) che legge lo stato del mondo e chiama uno strumento
- llm_memoria  lo stesso LLM con memoria: cosa è successo dal turno prima e il
            diario dei turni precedenti; a ogni turno scrive un racconto di due
            frasi, che il gioco mostra e che resta nel diario

Si misurano con valuta_aiutante.py (metrica nel registro, decisa prima).

    python aiutante.py          # stato del mondo al giorno 10 e scelta delle regole
"""
import json
import re
import time
from pathlib import Path
from random import Random

from azioni import PROBABILITA_RIVA, RAGGIO_RIVA, celle_di, regione_di
from strumenti import REGIONI_AIUTANTE, STRUMENTI_AIUTANTE
from world import (
    FOOD_PER_MEAL, GRASS_REGROWTH, HUNGER_PER_DAY, MAP_SIZE, TICKS_PER_DAY, WEATHER_DAYS,
    WINTER_HUNGER_PER_DAY, Terrain, in_scala_area,
)

TURNO_AIUTANTE = WEATHER_DAYS * TICKS_PER_DAY   # 40 passi = 5 giorni
LOG = Path(__file__).parent / "risultati" / "log_aiutante.jsonl"


def e_il_turno(world):
    """True se in questo passo tocca all'aiutante: ogni 40 passi, non al passo 0."""
    return world.tick > 0 and world.tick % TURNO_AIUTANTE == 0


# ---------------------------------------------------------------- lo stato del mondo
def stato(world):
    """Per ogni regione: conigli, cibo medio, erba alta, acqua, meteo e giorni che restano."""
    lato = world.width
    per_regione = {r: [] for r in REGIONI_AIUTANTE}
    for rabbit in world.rabbits:
        per_regione[regione_di(rabbit.x, rabbit.y, lato)].append(rabbit)
    out = {}
    for r in REGIONI_AIUTANTE:
        celle = celle_di(r, lato)
        erba = sum(world.tiles[y][x] is Terrain.TALL_GRASS for x, y in celle)
        acqua = sum(world.tiles[y][x] is Terrain.WATER for x, y in celle)
        conigli = per_regione[r]
        fine = world.meteo_fine.get(r)
        fine_letargo = getattr(world, "letargo_fine", {}).get(r)
        tane = sum(cella in world.tane for cella in celle)
        out[r] = {
            "conigli": len(conigli),
            "cibo_medio": round(sum(c.food for c in conigli) / len(conigli)) if conigli else None,
            "erba_alta": erba,
            "erba_alta_pct": round(100 * erba / len(celle)),
            "acqua_pct": round(100 * acqua / len(celle)),
            "meteo": world.meteo[r],
            "giorni_meteo": -(-(fine - world.tick) // TICKS_PER_DAY) if fine is not None else 0,
            "posti_tana": tane,
            "giorni_letargo": (-(-(fine_letargo - world.tick) // TICKS_PER_DAY)
                               if fine_letargo is not None and fine_letargo >= world.tick else 0),
        }
    return out


def stato_in_testo(world):
    giorno = world.tick // TICKS_PER_DAY + 1
    righe = [f"Giorno {giorno}. Conigli vivi: {len(world.rabbits)}."]
    if getattr(world, "survival", False):
        righe.append(f"Stagione su tutta la mappa: {world.season}. "
                     f"Tra {world.days_until_season} giorni arriva la prossima stagione ({world.next_season}).")
    coppie = sorted({tuple(sorted((regione_di(*p, world.width), regione_di(*q, world.width))))
                     for p, q in world.portali.items()})
    if coppie:
        righe.append("Portali già aperti fra: " + ", ".join(f"{p}-{q}" for p, q in coppie) + ".")
    righe.append("regione | conigli | cibo medio (0-100) | erba alta | acqua | meteo")
    for r, s in stato(world).items():
        meteo = s["meteo"] + (f" (ancora {s['giorni_meteo']} giorni)" if s["giorni_meteo"] else "")
        if s["giorni_letargo"]:
            meteo += f", letargo (ancora {s['giorni_letargo']} giorni)"
        if s["posti_tana"]:
            meteo += f", tane per {s['posti_tana']} conigli"
        cibo = "-" if s["cibo_medio"] is None else s["cibo_medio"]
        righe.append(f"{r} | {s['conigli']} | {cibo} | {s['erba_alta']} celle "
                     f"({s['erba_alta_pct']}%) | {s['acqua_pct']}% | {meteo}")
    return "\n".join(righe)


# ---------------------------------------------------------------- gli aiutanti
def nessuno(world, memoria=None):
    return []


def a_caso(world, memoria=None):
    """Un generatore proprio, per non toccare quello del mondo."""
    rng = Random(world.seed * 100_000 + world.tick)
    nome = rng.choice(sorted(STRUMENTI_AIUTANTE))
    args = {arg: rng.choice(valori) for arg, valori in STRUMENTI_AIUTANTE[nome].items()}
    return [{"tool": nome, "args": args}]


PORTALE_MINIMO = max(2, round(in_scala_area(30)))   # le regole aprono un portale solo con almeno 30 conigli
PORTALE_QUOTA = 0.6   # e se la regione più popolata ne ha più del 60%


def regole(world, memoria=None):
    """L'aiutante a regole. Il motivo della scelta, in una frase, resta in
    regole.motivo: serve al racconto dell'LLM."""
    chiamate, regole.motivo = _regole(world)
    return chiamate


regole.motivo = ""


def _regole(world):
    s = stato(world)
    abitate = [r for r in REGIONI_AIUTANTE if s[r]["conigli"]]
    if not abitate:
        return [], "non ci sono più conigli"
    brutto = [r for r in abitate if s[r]["meteo"] in ("inverno", "siccita")]
    if brutto:
        r = max(brutto, key=lambda r: s[r]["conigli"])
        return ([{"tool": "cambia_meteo", "args": {"evento": "normale", "regione": r}}],
                f"a {r} c'è {s[r]['meteo']} e ci vivono {s[r]['conigli']} conigli: col meteo normale "
                "l'erba torna a crescere")
    piu_popolata = max(abitate, key=lambda r: s[r]["conigli"])
    if s[piu_popolata]["acqua_pct"] == 0:   # prima di tutto da mangiare dove c'è la colonia
        return ([{"tool": "crea_acqua", "args": {"forma": "fiume", "regione": piu_popolata}}],
                f"la colonia vive soprattutto a {piu_popolata}, dove non c'è acqua: vicino all'acqua "
                "l'erba ricresce in fretta")
    inverno = abitate if world.season == "Inverno" else []
    inverno_vicino = abitate if world.next_season == "Inverno" and world.days_until_season <= 5 else inverno
    senza_posto = [r for r in inverno_vicino if s[r]["conigli"] > s[r]["posti_tana"]]
    if senza_posto:
        r = max(senza_posto, key=lambda r: s[r]["conigli"] - s[r]["posti_tana"])
        quando = "è inverno" if inverno else f"fra {world.days_until_season} giorni arriva l'inverno"
        return ([{"tool": "scava_tane", "args": {"regione": r}}],
                f"{quando} e a {r} ci sono più conigli ({s[r]['conigli']}) che posti in tana "
                f"({s[r]['posti_tana']}): in tana non si consuma cibo")
    senza_letargo = [r for r in inverno if not s[r]["giorni_letargo"]]
    if senza_letargo:
        r = max(senza_letargo, key=lambda r: s[r]["conigli"])
        return ([{"tool": "letargo", "args": {"regione": r}}],
                f"è inverno e l'erba non ricresce: in letargo i conigli di {r} consumano meno cibo")
    totale = sum(s[r]["conigli"] for r in abitate)
    if totale >= PORTALE_MINIMO and s[piu_popolata]["conigli"] > PORTALE_QUOTA * totale:
        # colonia ammassata: un portale (uno nuovo a ogni turno) verso la regione più verde
        a = max((r for r in REGIONI_AIUTANTE if r != piu_popolata),
                key=lambda r: (s[r]["acqua_pct"] > 0, s[r]["erba_alta"]))
        return ([{"tool": "portale", "args": {"da": piu_popolata, "a": a}}],
                f"più di metà dei conigli è ammassata a {piu_popolata}: il portale ne porta una parte "
                f"a {a}, dove c'è più erba")
    senza_acqua = [r for r in abitate if s[r]["acqua_pct"] == 0]
    if senza_acqua:
        r = max(senza_acqua, key=lambda r: s[r]["conigli"])
        return ([{"tool": "crea_acqua", "args": {"forma": "fiume", "regione": r}}],
                f"a {r} vivono {s[r]['conigli']} conigli ma non c'è acqua")
    r = max(abitate, key=lambda r: s[r]["conigli"])
    return ([{"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": r}}],
            f"le regioni abitate hanno già acqua: la pioggia raddoppia la ricrescita a {r}, "
            "la regione con più conigli")


# ---------------------------------------------------------------- gli attacchi del giocatore
# gli strumenti che colpiscono i conigli: la cronaca li racconta come attacchi
ATTACCHI = {"fuoco", "lava", "incendio", "siccita", "inverno", "caldo", "rimuovi_erba",
            "ombra_permanente", "ghiaccio", "distruggi_carote", "terremoto", "epidemia",
            "meteore", "tornado", "buco_nero", "voragine"}


def tipo_di_attacco(chiamata):
    """Il nome dell'attacco (in ATTACCHI), o None se non è un attacco
    (pioggia, meteo normale, un portale del giocatore, acqua...)."""
    if not isinstance(chiamata, dict) or not isinstance(chiamata.get("tool"), str):
        return None
    nome, args = chiamata["tool"], chiamata.get("args", {})
    if not isinstance(args, dict):
        return None
    if nome == "catastrofe":
        return args.get("tipo")
    if nome == "cambia_meteo":
        return args.get("evento") if args.get("evento") in ("siccita", "inverno", "caldo") else None
    return nome if nome in ATTACCHI else None


def regione_colpita(world, chiamata, area=None):
    """La regione dove l'attacco fa più danno: quella con più conigli dentro
    l'area colpita; senza area, la regione dell'attacco o la più popolata."""
    from collections import Counter
    lato = world.width
    if area:
        dentro = Counter(regione_di(r.x, r.y, lato) for r in world.rabbits if r.position in area)
        if dentro:
            return dentro.most_common(1)[0][0]
        return Counter(regione_di(x, y, lato) for x, y in area).most_common(1)[0][0]
    regione = chiamata.get("args", {}).get("regione")
    if regione in REGIONI_AIUTANTE:
        return regione
    popolazione = Counter(regione_di(r.x, r.y, lato) for r in world.rabbits)
    return popolazione.most_common(1)[0][0] if popolazione else None



# ---------------------------------------------------------------- i riflessi, con il tempo di reazione
# Dopo un attacco del giocatore l'aiutante ci mette RITARDO_RIFLESSO passi a reagire.
# Se a quel punto l'attacco è ancora in corso, risponde; se è già finito, è troppo tardi.
RITARDO_RIFLESSO = TICKS_PER_DAY // 2   # mezzo giorno: 4 passi, 4 secondi con il tick di default

# la contromossa dell'aiutante a regole, per tipo di attacco
#   pioggia: l'erba bruciata o sciolta ricresce il doppio
#   normale: toglie subito siccità, inverno o caldo
#   concime: l'erba tolta torna a crescere anche lontano dall'acqua
#   fuga:    un portale porta i conigli dalla regione colpita alla regione più verde
CONTROMOSSE = {
    "fuoco": "pioggia", "lava": "pioggia",
    "siccita": "normale", "inverno": "normale", "caldo": "normale",
    "ombra_permanente": "concime", "ghiaccio": "concime",
    "epidemia": "fuga", "meteore": "fuga", "tornado": "fuga", "buco_nero": "fuga",
}


def attacco_in_corso(world, chiamata, regione=None):
    """Controlla gli effetti ancora attivi nella regione del riflesso.

    Non distingue eventi dello stesso tipo sovrapposti nella stessa regione.
    Gli attacchi istantanei non hanno effetti attivi da contrastare.
    """
    tipo, t = tipo_di_attacco(chiamata), world.tick
    if tipo is None:
        return False
    regione = regione or regione_colpita(world, chiamata)
    if regione is None:
        return False
    celle = set(celle_di(regione, world.width))
    def attive(scadenze, inclusivo=False):
        return any(c in celle and (f >= t if inclusivo else f > t)
                   for c, f in scadenze.items())
    if tipo in ("siccita", "inverno", "caldo"):
        return (world.meteo.get(regione) == tipo
                or (tipo == "siccita" and attive(world.siccita_fine, True)))
    if tipo == "fuoco":
        return attive(world.fuoco_fine)
    if tipo == "ghiaccio":
        return attive(world.ghiaccio_fine)
    if tipo == "lava":
        return bool(celle.intersection(world.lava_attiva)) or any(celle.intersection(p) for p in world.colate)
    if tipo == "tornado":
        from azioni import _fascia_tornado, VELOCITA_TORNADO
        for vortice in world.tornado_attivi:
            x, y = vortice.x, vortice.y
            dx, dy = vortice.direzione
            for _ in range(vortice.tick_rimasti * VELOCITA_TORNADO):
                if not world.in_bounds(x, y):
                    break
                fascia = _fascia_tornado(world, x, y, dx, dy, vortice.larghezza,
                                         vortice.ferma_al_lago, vortice.area_limite)
                if not fascia:
                    break
                if celle.intersection(fascia):
                    return True
                x, y = x + dx, y + dy
        return False
    if tipo == "meteore":
        return any(celle.intersection(m.area) for m in world.meteore_in_volo)
    if tipo == "epidemia":
        return any(bool(celle.intersection(o.area_limite)) if o.area_limite is not None
                   else o.regione in (regione, "tutto") for o in world.ondate_epidemia)
    if tipo == "buco_nero":
        return any(b.fine > t and celle.intersection(b.area) for b in world.buchi_neri)
    if tipo == "ombra_permanente":
        return bool(celle.intersection(world.ombra))
    return False

def contromossa(world, chiamata, regione):
    """La contromossa dell'aiutante a regole all'attacco nella regione: [chiamata] o []."""
    tipo = tipo_di_attacco(chiamata)
    mossa = CONTROMOSSE.get(tipo)
    contromossa.motivo = ""
    if mossa is None or regione is None or not world.rabbits:
        return []
    if mossa == "pioggia":
        contromossa.motivo = f"dopo {tipo} a {regione} la pioggia fa ricrescere l'erba il doppio"
        return [{"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": regione}}]
    if mossa == "normale":
        contromossa.motivo = f"il meteo normale toglie {tipo} a {regione}"
        return [{"tool": "cambia_meteo", "args": {"evento": "normale", "regione": regione}}]
    if mossa == "concime":
        contromossa.motivo = f"dopo {tipo} a {regione} il concime fa tornare l'erba"
        return [{"tool": "concime", "args": {"regione": regione}}]
    s = stato(world)   # fuga: verso la regione più verde, meglio se con acqua
    altre = [r for r in REGIONI_AIUTANTE if r != regione]
    a = max(altre, key=lambda r: (s[r]["acqua_pct"] > 0, s[r]["erba_alta"]))
    contromossa.motivo = f"dopo {tipo} a {regione} un portale porta i conigli a {a}, dove c'è più erba"
    return [{"tool": "portale", "args": {"da": regione, "a": a}}]


contromossa.motivo = ""


def testo_riflesso(world, memoria, chiamata, regione):
    """Il testo per l'aiutante LLM quando deve reagire a un attacco ancora in corso."""
    nome = tipo_di_attacco(chiamata)
    return (testo_per_llm(world, memoria) + f"\n\nRIFLESSO: il giocatore ha lanciato {nome} a {regione} "
            "e l'attacco è ancora in corso. Scegli UNA contromossa che lo contrasti adesso.")


DESCRIZIONI = {
    "crea_acqua": "Crea acqua nella regione. fiume: una striscia larga 5 celle che attraversa "
                  "la regione, con un guado ogni 25 celle dove i conigli passano. lago: un "
                  "cerchio di raggio 10 celle in un punto a caso. Vicino all'acqua l'erba "
                  "ricresce in fretta; i conigli che si trovano dove nasce l'acqua annegano.",
    "cambia_meteo": "Cambia il meteo della regione per 5 giorni. pioggia: l'erba ricresce il "
                    "doppio. normale: toglie subito siccità o inverno.",
    "concime": "Per 5 giorni l'erba bassa di tutta la regione ricresce anche lontano "
               "dall'acqua: ogni giorno il 5% torna alta (meno d'inverno). Non annega nessuno "
               "e non blocca i conigli.",
    "scava_tane": "Scava una tana da 49 posti nella regione, vicino ai conigli che ci vivono. Le tane restano "
                  "per sempre. Chi è in una tana non consuma cibo; d'inverno i conigli vanno "
                  "nella tana libera più vicina (entro 40 passi) e ci restano fino alla primavera.",
    "letargo": "Per 5 giorni i conigli della regione stanno nelle tane e consumano solo il 40% "
               "del cibo. Serve a passare l'inverno, quando l'erba non ricresce.",
    "portale": "Apre due varchi collegati: l'ingresso dove i conigli della regione da sono più "
               "fitti, l'uscita dove c'è più erba alta nella regione a. Chi passa su un varco "
               "esce dall'altro, nei due sensi; i portali restano per sempre. Serve a dividere "
               "una colonia ammassata in una regione sola.",
}
DESCRIZIONE_REGIONE = "La regione in cui agire: nord, sud, est, ovest o centro."

SISTEMA = f"""Sei l'aiutante dei conigli in God Mode, un mondo di {MAP_SIZE} x {MAP_SIZE} celle diviso in \
5 regioni. Un giocatore cerca di sterminare i conigli con epidemie, incendi, siccità, \
inverno, acqua, meteore e altri poteri. Ogni 5 giorni puoi fare UNA sola azione, in UNA \
regione. Hai due obiettivi: far crescere la colonia il più possibile e portarla in tutta \
la mappa, in tutte e 5 le regioni. Una colonia sparsa ovunque è anche la più difficile \
da sterminare: nessuna catastrofe locale la colpisce tutta.

Come funziona il mondo:
- I conigli mangiano erba alta: un pasto dà {FOOD_PER_MEAL} di cibo e la cella diventa terra.
- Alla fine di ogni giorno un coniglio perde {HUNGER_PER_DAY} di cibo, {WINTER_HUNGER_PER_DAY} \
d'inverno. Se arriva alla fine del giorno con 0 di cibo muore di fame.
- Lontano dall'acqua l'erba mangiata torna alta molto lentamente: {GRASS_REGROWTH} celle al \
giorno su tutta la mappa.
- Vicino all'acqua (entro {RAGGIO_RIVA} celle) l'erba ricresce in fretta: ogni alba ogni cella \
torna alta con probabilità {round(PROBABILITA_RIVA * 100)}%.
- La ricrescita raddoppia con la pioggia, scende a un terzo con la siccità, si ferma con \
l'inverno; cambia anche con la stagione.
- La stessa stagione vale su tutta la mappa e cambia ogni 15 giorni. D'inverno l'erba \
ricresce pochissimo, in primavera il doppio.
- L'acqua non si attraversa e non si toglie: i conigli devono arrivarci a piedi.
- Il concime fa ricrescere un po' d'erba (5% al giorno) in tutta una regione per 5 giorni, \
anche lontano dall'acqua.
- Le tane salvano dall'inverno: chi è in tana non consuma cibo, e d'inverno i conigli ci vanno \
da soli. Ogni tana ha 49 posti e chi non trova posto resta fuori a cercare erba. Una colonia \
grande ha bisogno di più tane, scavate prima che l'inverno arrivi, vicino a dove vivono i conigli.
- Il fiume ha dei guadi ogni 25 celle: i conigli lo attraversano lì.
- In letargo i conigli di una regione consumano il 40% del cibo per 5 giorni: conviene \
quando l'erba non basta (inverno). Costa il turno: in quel turno niente acqua né pioggia.
- Con abbastanza cibo i conigli si riproducono: dal terzo al settimo giorno di vita, \
dopo un pasto che li lascia con almeno 90 di cibo, fanno 1 o 2 cuccioli. Un coniglio \
fertile senza altri conigli vicini cerca l'erba apposta per partorire.
- Metà dei giovani, fra il terzo e il quinto giorno di vita, si allontana verso la \
regione con meno conigli per circa 30 celle; se il cibo scende troppo torna a cercare erba.
- Un coniglio sazio gira per la mappa, di solito verso le zone con meno conigli; quando ha \
fame cerca l'erba alta più vicina. Dove ci sono troppi conigli vicini se ne vanno.
- Le carote nascono di rado; un coniglio che ne vede una vicina ci corre e quel giorno \
non consuma cibo.
- Una colonia divisa fra più regioni perde meno a ogni attacco. Preparare acqua o concime \
nelle regioni vicine a quella della colonia aiuta i giovani a fermarsi lì.
- Un meteo diverso da normale dura 5 giorni, poi torna normale da solo.
- Il portale (da, a) collega il punto più affollato della regione da con il punto più \
erboso della regione a: i conigli che ci passano sopra cambiano regione. Serve a non \
avere tutti i conigli in una zona sola.

Guarda lo stato del mondo e chiama esattamente uno strumento. Prima salva la colonia \
dai pericoli vicini (inverno, siccità, epidemia, fame); se non c'è un pericolo, aiuta i \
conigli ad arrivare nelle regioni dove sono pochi o assenti: un portale verso quella \
regione, oppure acqua o concime lì perché chi arriva trovi da mangiare e resti. Nessuno strumento crea erba \
direttamente, toglie acqua, ferma un'epidemia o aggiunge conigli."""


def configura(provider="groq", modello=None):
    import kit_llm
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
    kit_llm.configura(provider, modello)


# ---------------------------------------------------------------- il modello locale
OLLAMA = "http://127.0.0.1:11434"
MODELLO_LOCALE = "qwen2.5:3b-instruct-q4_K_M"   # lo stesso dei comandi divini


def ollama_pronto(modello=None, timeout=2):
    """True se Ollama risponde e ha il modello (senza scaricarlo)."""
    from urllib.request import urlopen
    try:
        with urlopen(f"{OLLAMA}/api/tags", timeout=timeout) as risposta:
            nomi = {m["name"] for m in json.load(risposta)["models"]}
    except Exception:
        return False
    return (modello or MODELLO_LOCALE) in nomi


def chiama_locale(messaggi, strumenti, modello=None, timeout=120):
    """Una chiamata con strumenti a Ollama (/api/chat), con la stessa forma di
    kit_llm.chiama_con_tool: così non tocca il client di kit_llm, che nel
    gioco può servire all'interprete con Groq."""
    from urllib.request import Request, urlopen
    corpo = {"model": modello or MODELLO_LOCALE, "messages": messaggi, "tools": strumenti,
             "stream": False, "options": {"temperature": 0}}
    richiesta = Request(f"{OLLAMA}/api/chat", data=json.dumps(corpo, ensure_ascii=False).encode(),
                        headers={"Content-Type": "application/json"})
    with urlopen(richiesta, timeout=timeout) as risposta:
        messaggio = json.load(risposta)["message"]
    out = {"role": "assistant", "content": messaggio.get("content") or ""}
    if messaggio.get("tool_calls"):
        out["tool_calls"] = [
            {"type": "function", "function": {
                "name": tc["function"]["name"],
                "arguments": json.dumps(tc["function"].get("arguments") or {}, ensure_ascii=False)}}
            for tc in messaggio["tool_calls"]]
    return out


# ---------------------------------------------------------------- la cronaca
CRONACA = """Sei l'aiutante dei conigli in un gioco: un giocatore cerca di sterminarli e tu \
li proteggi. Ogni 5 giorni racconti al giocatore cosa è successo. Le azioni le hai già \
scelte e fatte: non cambiarle e non proporne altre. Scrivi da 3 a 4 frasi in italiano, \
in prima persona, rivolgendoti al giocatore con il tu e con un tono vivace: i suoi \
attacchi, come hai risposto e perché, e come sta la colonia. Nomina ogni tua azione con \
la sua regione. Usa solo i fatti che ti do: non aggiungere effetti, numeri o azioni che \
non ci sono. Niente elenchi, niente titoli, niente virgolette, niente emoji."""
MAX_FRASI = 4   # il codice taglia la cronaca: il modello piccolo spesso ne scrive di più


def prime_frasi(testo, n):
    """Le prime n frasi del testo (finiscono con . ! o ?)."""
    frasi = re.findall(r"[^.!?]+[.!?]+", testo)
    return " ".join(f.strip() for f in frasi[:n]) if frasi else testo


def cronaca(fatti, provider="groq", modello=None, timeout=60):
    """La cronaca degli ultimi giorni, scritta da un LLM a partire dai fatti
    (attacchi, azione del turno, come sta la colonia). provider
    "groq" (kit_llm già configurato) o "locale" (Ollama). Restituisce "" se
    l'LLM non risponde: il gioco va avanti."""
    from urllib.request import Request, urlopen
    t0 = time.perf_counter()
    messaggi = [{"role": "system", "content": CRONACA}, {"role": "user", "content": fatti}]
    if provider == "groq":
        import kit_llm
        nome_modello = kit_llm.STATO["modello"]
    else:
        nome_modello = modello or MODELLO_LOCALE
    riga = {"cronaca_di": fatti, "provider": provider, "modello": nome_modello}
    try:
        if provider == "groq":
            testo = kit_llm.chiama(messaggi, temperature=0.3, tentativi=3, max_tokens=600)
            testo = re.sub(r"<think>.*?</think>", "", testo, flags=re.S)   # i modelli che ragionano
        else:
            corpo = {"model": nome_modello, "stream": False, "messages": messaggi,
                     "options": {"temperature": 0.3, "num_predict": 220}}
            richiesta = Request(f"{OLLAMA}/api/chat", data=json.dumps(corpo, ensure_ascii=False).encode(),
                                headers={"Content-Type": "application/json"})
            with urlopen(richiesta, timeout=timeout) as risposta:
                testo = json.load(risposta)["message"]["content"]
        testo = prime_frasi(" ".join(testo.replace('"', "").split()), MAX_FRASI)
    except Exception as e:
        riga["errore"] = f"{type(e).__name__}: {e}"
        testo = ""
    riga.update(cronaca=testo, latenza_s=round(time.perf_counter() - t0, 3))
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(riga, ensure_ascii=False) + "\n")
    return testo


class Cronista:
    """Raccoglie i fatti fra una cronaca e l'altra: attacchi del giocatore,
    e azione del turno, ciascuno con il suo motivo; alla fine aggiunge
    come è cambiata la colonia dall'ultima cronaca."""
    def __init__(self, world):
        self.fatti = []
        self.memoria = Memoria()   # solo per la differenza di conigli, nati e morti
        self.memoria.foto = Memoria._foto(world)

    def comando(self, chiamata, regione, messaggio):
        """Un comando del giocatore eseguito: un attacco o un'altra azione."""
        tipo = "Attacco del giocatore" if tipo_di_attacco(chiamata) else "Comando del giocatore"
        dove = f" a {regione}" if regione else ""
        self.fatti.append(f"{tipo}: {descrivi_azione(chiamata)}{dove}. Effetto: {messaggio}")

    def azione(self, tipo, chiamata, motivo, effetto):
        self.fatti.append(f"{tipo}: {descrivi_azione(chiamata)}. Perché: {motivo or '-'}. Effetto: {effetto}")

    def chiudi(self, world):
        """Il testo dei fatti per la cronaca; poi si ricomincia da capo."""
        testo = "\n".join(f"- {f}" for f in self.fatti) or "- Nessun attacco e nessuna azione."
        testo += f"\nLa colonia: {self.memoria.accaduto(world)}"
        if world.season:
            testo += f"\nStagione: {world.season}, fra {world.days_until_season} giorni {world.next_season}."
        self.fatti = []
        self.memoria.foto = Memoria._foto(world)
        return testo


def descrivi_azione(chiamata):
    """Una chiamata in parole semplici, per il racconto."""
    if chiamata is None:
        return "nessuna azione"
    return f"{chiamata['tool']}({', '.join(f'{k}={v}' for k, v in chiamata['args'].items())})"


# ---------------------------------------------------------------- la memoria
class Memoria:
    """Cosa ricorda l'aiutante in una partita: per ogni turno i fatti (conigli,
    nascite, morti per causa dal turno prima), l'azione, l'esito e il racconto.

    Si tiene una "foto" del mondo dopo ogni azione: al turno dopo, la
    differenza con la foto dice cosa è successo nel frattempo.
    """
    def __init__(self):
        self.diario = []
        self.foto = None

    @staticmethod
    def _foto(world):
        return {"giorno": world.tick // TICKS_PER_DAY + 1, "conigli": len(world.rabbits),
                "nascite": world.births, "morti": {k.value: v for k, v in world.deaths.items()}}

    def accaduto(self, world):
        """Cosa è successo dal turno prima, in una frase di fatti."""
        ora = self._foto(world)
        if self.foto is None:
            return f"Primo turno: giorno {ora['giorno']}, {ora['conigli']} conigli."
        prima = self.foto
        morti = {c: n - prima["morti"].get(c, 0) for c, n in ora["morti"].items()}
        morti = ", ".join(f"{c} {n}" for c, n in sorted(morti.items(), key=lambda m: -m[1]) if n)
        meteo = ", ".join(f"{r} {m}" for r, m in world.meteo.items() if m != "normale") or "normale ovunque"
        return (f"Dal giorno {prima['giorno']} al giorno {ora['giorno']}: conigli da {prima['conigli']} "
                f"a {ora['conigli']}, nati {ora['nascite'] - prima['nascite']}, morti: {morti or 'nessuno'}. "
                f"Meteo adesso: {meteo}.")

    def registra(self, world, accaduto, chiamata, esito, racconto=""):
        """Dopo l'azione: una voce nel diario e una foto nuova."""
        azione = "nessuna" if chiamata is None else (
            f"{chiamata['tool']}({', '.join(f'{k}={v}' for k, v in chiamata['args'].items())})")
        self.diario.append({"giorno": world.tick // TICKS_PER_DAY + 1, "accaduto": accaduto,
                            "azione": azione, "esito": esito, "racconto": racconto})
        self.foto = self._foto(world)

    def in_testo(self, ultime=4):
        if not self.diario:
            return "Il diario è vuoto: è il tuo primo turno."
        return "\n".join(f"- giorno {v['giorno']}: {v['accaduto']} Hai fatto {v['azione']} "
                         f"({v['esito']}). Il tuo racconto: {v['racconto'] or '-'}"
                         for v in self.diario[-ultime:])


REGOLA_MEMORIA = """

Hai una memoria: il diario dei tuoi turni precedenti e cosa è successo dall'ultimo turno. \
Usala per capire cosa sta facendo il giocatore e se le tue azioni hanno funzionato. In ogni \
chiamata scrivi nel campo racconto due frasi brevi per il giocatore: cosa è successo negli \
ultimi giorni e perché scegli questa azione."""
DESCRIZIONE_RACCONTO = ("Due frasi brevi: cosa è successo negli ultimi giorni e perché scegli "
                        "questa azione.")


def testo_per_llm(world, memoria=None):
    """Il messaggio per l'LLM: lo stato, e con la memoria anche cosa è successo e il diario."""
    testo = stato_in_testo(world)
    if memoria is not None:
        testo += (f"\n\nCosa è successo dall'ultimo turno: {memoria.accaduto(world)}"
                  f"\n\nIl tuo diario:\n{memoria.in_testo()}")
    return testo


def llm(world, memoria=None):
    """L'aiutante LLM senza memoria: lo stato del mondo, poi una chiamata al modello."""
    return llm_da_testo(testo_per_llm(world), world.seed, world.tick)


def llm_memoria(world, memoria):
    """L'aiutante LLM con memoria e racconto."""
    return llm_da_testo(testo_per_llm(world, memoria), world.seed, world.tick, con_racconto=True)


def _schemi(con_racconto):
    from sistema_llm import schemi
    out = schemi(strumenti=STRUMENTI_AIUTANTE, descrizioni=DESCRIZIONI,
                 descrizione_regione=DESCRIZIONE_REGIONE)
    for s in out:   # per l'aiutante tutti gli argomenti sono obbligatori, regione compresa
        s["function"]["parameters"]["required"] = list(s["function"]["parameters"]["properties"])
    if con_racconto:
        for s in out:
            parametri = s["function"]["parameters"]
            parametri["properties"]["racconto"] = {"type": "string", "description": DESCRIZIONE_RACCONTO}
            parametri["required"] = parametri["required"] + ["racconto"]
    return out


def llm_da_testo(testo, seed=None, tick=None, con_racconto=False, locale=None):
    """Una chiamata al modello con il messaggio già in testo (così nel gioco gira
    in un thread senza leggere il mondo). Si tiene solo la prima tool call:
    l'aiutante fa un'azione per turno. Il racconto si toglie dagli argomenti
    prima del validatore e resta in llm_da_testo.ultima["racconto"]. Se l'API
    non risponde, nessuna azione, e l'errore va nel log."""
    import kit_llm
    t0 = time.perf_counter()
    modello = (locale or MODELLO_LOCALE) if locale is not None else kit_llm.STATO["modello"]
    riga = {"seed": seed, "tick": tick, "messaggio": testo, "memoria": con_racconto,
            "modello": modello}
    chiamate = []
    try:
        sistema = SISTEMA + (REGOLA_MEMORIA if con_racconto else "")
        messaggi = [{"role": "system", "content": sistema}, {"role": "user", "content": testo}]
        if locale is not None:   # locale="" vuol dire il modello locale predefinito
            msg = chiama_locale(messaggi, _schemi(con_racconto), locale or None)
        else:
            msg = kit_llm.chiama_con_tool(messaggi, _schemi(con_racconto))
        for tc in msg.get("tool_calls", [])[:1]:
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {"_json_non_leggibile": tc["function"]["arguments"]}
            riga["racconto"] = str(args.pop("racconto", "") or "")
            chiamate.append({"tool": tc["function"]["name"], "args": args})
        riga["testo"] = msg.get("content", "")
        riga["tool_call_ricevute"] = len(msg.get("tool_calls", []))
    except Exception as e:
        riga["errore"] = f"{type(e).__name__}: {e}"
    riga.update(chiamate=chiamate, latenza_s=round(time.perf_counter() - t0, 3))
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(riga, ensure_ascii=False) + "\n")
    llm_da_testo.ultima = riga
    return chiamate


def locale_memoria(world, memoria):
    """L'aiutante con memoria e racconto sul modello locale (Ollama)."""
    return llm_da_testo(testo_per_llm(world, memoria), world.seed, world.tick, con_racconto=True,
                        locale="")


AIUTANTI = {"nessuno": nessuno, "a_caso": a_caso, "regole": regole, "llm": llm,
            "llm_memoria": llm_memoria, "locale_memoria": locale_memoria}


if __name__ == "__main__":
    from world import World
    w = World(1)
    for _ in range(10 * TICKS_PER_DAY):
        w.step()
    print(stato_in_testo(w))
    print("regole:", regole(w))
