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
import time
from pathlib import Path
from random import Random

from azioni import PROBABILITA_RIVA, RAGGIO_RIVA, celle_di, regione_di
from strumenti import REGIONI_AIUTANTE, STRUMENTI_AIUTANTE
from world import (
    EPIDEMIC_INTERVAL, FOOD_PER_MEAL, GRASS_REGROWTH, HUNGER_PER_TICK, TICKS_PER_DAY, WEATHER_DAYS,
    WINTER_HUNGER_PER_TICK, Terrain,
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
        if world.epidemic_region:
            righe.append(f"Attenzione: domani epidemia a {world.epidemic_region} "
                         "(ogni coniglio lì muore con probabilità 50%).")
        else:
            giorni = EPIDEMIC_INTERVAL - world.epidemic_day
            righe.append(f"Prossima epidemia fra {giorni} giorni, nella regione che avrà più conigli.")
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


PORTALE_MINIMO = 30   # le regole aprono un portale solo con almeno 30 conigli
PORTALE_QUOTA = 0.6   # e se la regione più popolata ne ha più del 60%


def regole(world, memoria=None):
    s = stato(world)
    abitate = [r for r in REGIONI_AIUTANTE if s[r]["conigli"]]
    if not abitate:
        return []
    brutto = [r for r in abitate if s[r]["meteo"] in ("inverno", "siccita")]
    if brutto:
        r = max(brutto, key=lambda r: s[r]["conigli"])
        return [{"tool": "cambia_meteo", "args": {"evento": "normale", "regione": r}}]
    piu_popolata = max(abitate, key=lambda r: s[r]["conigli"])
    if s[piu_popolata]["acqua_pct"] == 0:   # prima di tutto da mangiare dove c'è la colonia
        return [{"tool": "crea_acqua", "args": {"forma": "fiume", "regione": piu_popolata}}]
    inverno = abitate if world.season == "Inverno" else []
    inverno_vicino = abitate if world.next_season == "Inverno" and world.days_until_season <= 5 else inverno
    senza_posto = [r for r in inverno_vicino if s[r]["conigli"] > s[r]["posti_tana"]]
    if senza_posto:
        r = max(senza_posto, key=lambda r: s[r]["conigli"] - s[r]["posti_tana"])
        return [{"tool": "scava_tane", "args": {"regione": r}}]
    senza_letargo = [r for r in inverno if not s[r]["giorni_letargo"]]
    if senza_letargo:
        r = max(senza_letargo, key=lambda r: s[r]["conigli"])
        return [{"tool": "letargo", "args": {"regione": r}}]
    totale = sum(s[r]["conigli"] for r in abitate)
    if totale >= PORTALE_MINIMO and s[piu_popolata]["conigli"] > PORTALE_QUOTA * totale:
        # colonia ammassata: un portale (uno nuovo a ogni turno) verso la regione più verde
        a = max((r for r in REGIONI_AIUTANTE if r != piu_popolata),
                key=lambda r: (s[r]["acqua_pct"] > 0, s[r]["erba_alta"]))
        return [{"tool": "portale", "args": {"da": piu_popolata, "a": a}}]
    senza_acqua = [r for r in abitate if s[r]["acqua_pct"] == 0]
    if senza_acqua:
        r = max(senza_acqua, key=lambda r: s[r]["conigli"])
        return [{"tool": "crea_acqua", "args": {"forma": "fiume", "regione": r}}]
    r = max(abitate, key=lambda r: s[r]["conigli"])
    return [{"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": r}}]


# ---------------------------------------------------------------- i riflessi
RICARICA_RIFLESSO = TICKS_PER_DAY   # al massimo un riflesso al giorno (8 passi)

# attacco del giocatore -> che cosa fa il riflesso nella regione colpita
#   pioggia: l'erba bruciata o sciolta ricresce il doppio
#   normale: toglie subito siccità, inverno o caldo
#   concime: l'erba tolta torna a crescere anche lontano dall'acqua
#   tane:    le tane crollate si riscavano
#   fuga:    un portale porta i conigli dalla regione colpita alla regione più verde
RIFLESSI = {
    "fuoco": "pioggia", "lava": "pioggia", "incendio": "pioggia",
    "siccita": "normale", "inverno": "normale", "caldo": "normale",
    "rimuovi_erba": "concime", "ombra_permanente": "concime", "ghiaccio": "concime",
    "distruggi_carote": "concime",
    "terremoto": "tane",
    "epidemia": "fuga", "meteore": "fuga", "tornado": "fuga", "buco_nero": "fuga",
    "voragine": "fuga",
}


def tipo_di_attacco(chiamata):
    """Il nome dell'attacco nella tabella RIFLESSI, o None se non è un attacco
    (pioggia, meteo normale, un portale del giocatore, acqua...)."""
    nome, args = chiamata["tool"], chiamata.get("args", {})
    if nome == "catastrofe":
        return args.get("tipo")
    if nome == "cambia_meteo":
        return args.get("evento") if args.get("evento") in ("siccita", "inverno", "caldo") else None
    return nome if nome in RIFLESSI else None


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


def riflesso(world, chiamata, regione):
    """La contromossa immediata a un attacco nella regione: [chiamata] o []."""
    mossa = RIFLESSI.get(tipo_di_attacco(chiamata))
    if mossa is None or regione is None or not world.rabbits:
        return []
    if mossa in ("pioggia", "normale"):
        return [{"tool": "cambia_meteo", "args": {"evento": mossa, "regione": regione}}]
    if mossa == "concime":
        return [{"tool": "concime", "args": {"regione": regione}}]
    if mossa == "tane":
        return [{"tool": "scava_tane", "args": {"regione": regione}}]
    s = stato(world)   # fuga: verso la regione più verde, meglio se con acqua
    altre = [r for r in REGIONI_AIUTANTE if r != regione]
    a = max(altre, key=lambda r: (s[r]["acqua_pct"] > 0, s[r]["erba_alta"]))
    return [{"tool": "portale", "args": {"da": regione, "a": a}}]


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

SISTEMA = f"""Sei l'aiutante dei conigli in God Mode, un mondo di 128 x 128 celle diviso in \
5 regioni. Un giocatore cerca di sterminare i conigli con epidemie, incendi, siccità, \
inverno, acqua, meteore e altri poteri. Ogni 5 giorni puoi fare UNA sola azione, in UNA \
regione. Hai due obiettivi: far crescere la colonia il più possibile e portarla in tutta \
la mappa, in tutte e 5 le regioni. Una colonia sparsa ovunque è anche la più difficile \
da sterminare: nessuna catastrofe locale la colpisce tutta.

Come funziona il mondo:
- I conigli mangiano erba alta: un pasto dà {FOOD_PER_MEAL} di cibo e la cella diventa terra.
- Ogni passo (8 al giorno) un coniglio perde {HUNGER_PER_TICK} di cibo, {WINTER_HUNGER_PER_TICK} \
d'inverno. Se resta a 0 muore di fame.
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
- Le carote nascono di rado; un coniglio che ne vede una vicina ci corre e per 5 passi \
non consuma cibo.
- Ogni 20 giorni un'epidemia colpisce la regione con più conigli e ne uccide la metà: \
una colonia divisa fra più regioni perde meno. Preparare acqua o concime nelle regioni \
vicine a quella della colonia aiuta i giovani a fermarsi lì.
- Un meteo diverso da normale dura 5 giorni, poi torna normale da solo.
- Il portale (da, a) collega il punto più affollato della regione da con il punto più \
erboso della regione a: i conigli che ci passano sopra cambiano regione. Serve a non \
avere tutti i conigli in una zona sola.

A ogni attacco del giocatore scatta da solo un riflesso (al massimo uno al giorno): \
pioggia dopo fuoco e lava, meteo normale dopo siccità, inverno e caldo, concime dopo \
che l'erba è stata tolta, tane nuove dopo un terremoto, un portale di fuga dopo \
epidemie, meteore, tornado e buchi neri. Tu non devi rincorrere gli attacchi: pensa \
alla strategia dei prossimi 5 giorni.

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
