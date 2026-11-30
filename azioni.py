"""Gli effetti degli strumenti sul mondo (PROGETTO.md, sezione 13).

Il gioco chiama `esegui(world, chiamata)` con una chiamata prodotta da un
interprete (baseline o LLM). La chiamata passa dallo stesso validatore della
valutazione (strumenti.py) e solo dopo cambia il `World` di world.py.

Corrispondenze con world.py:

- erba = Terrain.TALL_GRASS (si può mangiare)
- erba bassa = Terrain.SHORT_GRASS (può ricrescere)
- terra sterile = Terrain.BARREN (attraversabile, senza ricrescita)
- acqua = Terrain.WATER
- world.tiles[y][x]: y = riga (0 = bordo nord), x = colonna (0 = bordo ovest)

Il meteo di ogni regione è in `world.meteo` e parte da "normale".

Due funzioni servono al game loop, non agli strumenti:

- ricrescita_del_giorno(world)  applica la ricrescita in base al meteo
- consumo_fame(world, rabbit)  restituisce il consumo di cibo del passo

Se world.py le usa, deve importarle dentro il metodo (import locale),
perché azioni.py importa già world.py.
"""
from functools import lru_cache

from strumenti import STRUMENTI, STRUMENTI_PARTITA, normalizza, valida
from world import (
    GRASS_REGROWTH, GRASS_WEATHER_MULTIPLIER, HUNGER_PER_TICK, TICKS_PER_DAY, WEATHER_DAYS,
    WINTER_HUNGER_PER_TICK, DeathCause, Terrain, World,
)
from world import REGIONS as REGIONI

PROBABILITA_EPIDEMIA = 0.5
PESO_PRATO_UMIDO = 3


# ---------------------------------------------------------------- regioni
def regione_di(x, y, lato):
    """La regione di una cella. Ogni cella sta in una sola regione.

    Centro: il quadrato del terzo centrale. Il resto della mappa si divide
    lungo le diagonali: una cella appartiene al bordo a cui è più vicina.
    A pari distanza vince il primo in quest'ordine: nord, sud, ovest, est.
    """
    terzo = lato // 3
    if terzo <= y < lato - terzo and terzo <= x < lato - terzo:
        return "centro"
    distanze = [(y, "nord"), (lato - 1 - y, "sud"), (x, "ovest"), (lato - 1 - x, "est")]
    return min(distanze, key=lambda d: d[0])[1]


@lru_cache(maxsize=4)
def celle_per_regione(lato):
    """Regione -> lista delle celle (x, y). Calcolata una volta per lato."""
    celle = {r: [] for r in REGIONI}
    for y in range(lato):
        for x in range(lato):
            celle[regione_di(x, y, lato)].append((x, y))
    return celle


def celle_di(regione, lato):
    celle = celle_per_regione(lato)
    if regione == "tutto":
        return [cella for gruppo in celle.values() for cella in gruppo]
    return celle[regione]


def _cambia_terreno(world, celle, da, a):
    """Cambia in `a` le celle che sono `da`. Restituisce quante ne ha cambiate."""
    n = 0
    for x, y in celle:
        if world.tiles[y][x] is da:
            world.tiles[y][x] = a
            n += 1
    if n:
        world.terrain_version += 1   # così la grafica ridisegna il terreno
    return n


# ---------------------------------------------------------------- gli strumenti
def ripristina_erba(world, regione):
    """L'erba bassa della regione torna alta."""
    n = _cambia_terreno(world, celle_di(regione, world.width), Terrain.SHORT_GRASS, Terrain.TALL_GRASS)
    return {"messaggio": f"{n} celle tornano erba ({regione})", "celle": n}


def cambia_meteo(world, evento, regione):
    """Il meteo dura WEATHER_DAYS giorni (5) dal comando, poi la regione torna
    normale (World.expire_weather). Un nuovo comando fa ripartire i 5 giorni;
    "normale" toglie subito il meteo."""
    ultimo_passo = world.tick + WEATHER_DAYS * TICKS_PER_DAY
    for r in REGIONI:
        if regione in ("tutto", r):
            world.meteo[r] = evento
            if evento == "normale":
                world.meteo_fine.pop(r, None)
            else:
                world.meteo_fine[r] = ultimo_passo
    durata = "" if evento == "normale" else f" per {WEATHER_DAYS} giorni"
    return {"messaggio": f"meteo {evento}{durata} ({regione})"}


def catastrofe(world, tipo, regione):
    """Epidemia: ogni coniglio della regione muore con probabilità 50%; le
    morti si registrano come le altre (World.record_death).
    Incendio: l'erba della regione diventa terra; i conigli non muoiono subito.
    """
    if tipo == "epidemia":
        sopravvissuti, morti = [], []
        for rabbit in world.rabbits:
            colpito = regione == "tutto" or regione_di(rabbit.x, rabbit.y, world.width) == regione
            if colpito and world.rng.random() < PROBABILITA_EPIDEMIA:
                world.record_death(rabbit, DeathCause.EPIDEMIC)
                morti.append(rabbit)
            else:
                sopravvissuti.append(rabbit)
        world.rabbits = sopravvissuti
        return {"messaggio": f"epidemia ({regione}): {len(morti)} conigli morti", "morti": morti}

    n = _cambia_terreno(world, celle_di(regione, world.width), Terrain.TALL_GRASS, Terrain.SHORT_GRASS)
    return {"messaggio": f"incendio ({regione}): {n} celle d'erba bruciate", "morti": []}


LARGHEZZA_FIUME = 5
RAGGIO_LAGO = 10
SPOSTAMENTO_MASSIMO_FIUME = 8   # di quante celle il fiume può allontanarsi dal suo asse


GUADO_OGNI = 25
LARGHEZZA_GUADO = 3


def _celle_fiume(world, regione):
    """Una striscia larga 5 celle che attraversa la regione da un bordo all'altro.

    Nord e sud: orizzontale, a metà della fascia. Ovest ed est: verticale, a
    metà della fascia. Centro e tutto: verticale, nel mezzo della mappa. A ogni
    passo l'asse si sposta a caso di una cella (seed della partita), restando
    entro 8 celle dal punto di partenza. Si tengono solo le celle della regione.
    Ogni GUADO_OGNI celle lungo il fiume c'è un guado largo LARGHEZZA_GUADO:
    lì non c'è acqua e i conigli attraversano.
    """
    lato = world.width
    fascia = lato // 3
    verticale, partenza = {
        "nord": (False, fascia // 2), "sud": (False, lato - 1 - fascia // 2),
        "ovest": (True, fascia // 2), "est": (True, lato - 1 - fascia // 2),
    }.get(regione, (True, lato // 2))
    ammesse = None if regione == "tutto" else set(celle_di(regione, lato))
    meta = LARGHEZZA_FIUME // 2
    asse, celle = partenza, []
    for t in range(lato):
        guado = t % GUADO_OGNI >= GUADO_OGNI - LARGHEZZA_GUADO
        for d in ([] if guado else range(-meta, meta + 1)):
            x, y = (asse + d, t) if verticale else (t, asse + d)
            if 0 <= x < lato and 0 <= y < lato and (ammesse is None or (x, y) in ammesse):
                celle.append((x, y))
        asse += world.rng.choice((-1, 0, 0, 1))
        asse = max(partenza - SPOSTAMENTO_MASSIMO_FIUME, min(partenza + SPOSTAMENTO_MASSIMO_FIUME, asse))
    return celle


@lru_cache(maxsize=16)
def _centri_lago(lato, regione):
    """Le celle della regione dove un lago di raggio 10 ci sta tutto dentro.

    Basta controllare il bordo del cerchio: le regioni non hanno buchi più
    piccoli del lago.
    """
    dentro = set(celle_di(regione, lato))
    r = RAGGIO_LAGO
    bordo = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)
             if (r - 1) ** 2 < dx * dx + dy * dy <= r * r]
    return [(x, y) for x, y in celle_di(regione, lato)
            if all((x + dx, y + dy) in dentro for dx, dy in bordo)]


def _celle_lago(world, regione):
    """Un cerchio di raggio 10 celle, in un punto a caso della regione, tutto dentro la regione."""
    cx, cy = world.rng.choice(_centri_lago(world.width, regione))
    r = RAGGIO_LAGO
    return [(cx + dx, cy + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)
            if dx * dx + dy * dy <= r * r]


def crea_acqua(world, forma, regione):
    """Un fiume o un lago nella regione. I conigli sulle celle che diventano
    acqua annegano (World.set_water, PROGETTO.md sezione 3)."""
    celle = _celle_fiume(world, regione) if forma == "fiume" else _celle_lago(world, regione)
    annegati_prima = world.deaths[DeathCause.DROWNING]
    nuove = 0
    for x, y in celle:
        nuove += world.tiles[y][x] is not Terrain.WATER
        world.set_water(x, y)
    annegati = world.deaths[DeathCause.DROWNING] - annegati_prima
    return {"messaggio": f"{forma} ({regione}): {nuove} celle d'acqua, {annegati} conigli annegati"}


FAME_IN_LETARGO = 0.4   # in letargo un coniglio consuma il 40% del cibo


def letargo(world, regione):
    """Per WEATHER_DAYS giorni (5) i conigli della regione stanno nelle tane e
    consumano il 40% del cibo (consumo_fame). Un nuovo comando fa ripartire i
    5 giorni. Il costo è il turno dell'aiutante: niente acqua né meteo."""
    ultimo_passo = world.tick + WEATHER_DAYS * TICKS_PER_DAY
    if not hasattr(world, "letargo_fine"):   # regione -> ultimo passo del letargo
        world.letargo_fine = {}
    for r in REGIONI:
        if regione in ("tutto", r):
            world.letargo_fine[r] = ultimo_passo
    n = sum(regione in ("tutto", regione_di(c.x, c.y, world.width)) for c in world.rabbits)
    return {"messaggio": f"letargo per {WEATHER_DAYS} giorni ({regione}): {n} conigli nelle tane"}


PROBABILITA_CONCIME = 0.05   # al giorno, per stagione e meteo, su tutta l'erba bassa della regione


def concime(world, regione):
    """Per WEATHER_DAYS giorni (5) l'erba bassa della regione ricresce anche
    lontano dall'acqua: all'alba ogni cella torna alta con probabilità 5%
    (per stagione e meteo, ricrescita_concime). Un nuovo comando fa ripartire
    i 5 giorni."""
    ultimo_passo = world.tick + WEATHER_DAYS * TICKS_PER_DAY
    if not hasattr(world, "concime_fine"):   # regione -> ultimo passo del concime
        world.concime_fine = {}
    for r in REGIONI:
        if regione in ("tutto", r):
            world.concime_fine[r] = ultimo_passo
    return {"messaggio": f"concime per {WEATHER_DAYS} giorni ({regione})"}


def ricrescita_concime(world):
    """All'alba, nelle regioni concimate, ogni cella di erba bassa torna alta
    con probabilità PROBABILITA_CONCIME per stagione e meteo. Restituisce quante."""
    attive = [r for r, fine in getattr(world, "concime_fine", {}).items() if world.tick <= fine]
    n = 0
    for r in attive:
        p = PROBABILITA_CONCIME * world.season_factor(r) * GRASS_WEATHER_MULTIPLIER[world.meteo[r]]
        for x, y in celle_di(r, world.width):
            if world.tiles[y][x] is Terrain.SHORT_GRASS and world.rng.random() < p:
                world.tiles[y][x] = Terrain.TALL_GRASS
                n += 1
    if n:
        world.terrain_version += 1
    return n


RAGGIO_TANA = 4   # una tana è un cerchio di raggio 4: 49 celle, un coniglio per cella


@lru_cache(maxsize=16)
def _centri_tana(lato, regione):
    """Le celle della regione dove una tana di raggio RAGGIO_TANA ci sta tutta dentro."""
    dentro = set(celle_di(regione, lato))
    r = RAGGIO_TANA
    cerchio = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    return [(x, y) for x, y in celle_di(regione, lato)
            if all((x + dx, y + dy) in dentro for dx, dy in cerchio)], tuple(cerchio)


def scava_tane(world, regione):
    """Una tana di 49 celle nella regione, il più vicino possibile ai conigli
    che ci vivono (a caso se la regione è vuota), senza acqua e senza
    sovrapporsi alle tane che ci sono già. Le tane restano per sempre; chi è in una
    cella di tana non consuma cibo (consumo_fame) e d'inverno, nella sfida, i
    conigli ci vanno e ci restano fino alla primavera (World.daytime_actions)."""
    centri, cerchio = _centri_tana(world.width, regione)
    abitanti = [c for c in world.rabbits if regione in ("tutto", regione_di(c.x, c.y, world.width))]
    if abitanti:   # vicino ai conigli della regione: prima i centri più vicini al loro baricentro
        mx = sum(c.x for c in abitanti) / len(abitanti)
        my = sum(c.y for c in abitanti) / len(abitanti)
        ordine = sorted(centri, key=lambda c: (c[0] - mx) ** 2 + (c[1] - my) ** 2)
    else:
        ordine = world.rng.sample(centri, len(centri))
    for cx, cy in ordine:
        celle = [(cx + dx, cy + dy) for dx, dy in cerchio]
        if all(world.tiles[y][x] is not Terrain.WATER for x, y in celle) and not set(celle) & world.tane:
            break
    else:
        return {"messaggio": f"nessun posto per una tana ({regione})"}
    nuove = len(set(celle) - world.tane)
    world.tane.update(celle)
    if not hasattr(world, "tane_centri"):   # per la grafica: uno sprite per tana
        world.tane_centri = []
    world.tane_centri.append((cx, cy))
    world.terrain_version += 1
    return {"messaggio": f"tana ({regione}): {nuove} posti nuovi, {len(world.tane)} in tutto"}


def in_letargo(world, rabbit):
    """True se il coniglio è in una regione in letargo in questo passo."""
    fine = getattr(world, "letargo_fine", {}).get(regione_di(rabbit.x, rabbit.y, world.width))
    return fine is not None and world.tick <= fine


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe, "crea_acqua": crea_acqua, "letargo": letargo,
          "concime": concime, "scava_tane": scava_tane}


def esegui(world: World, chiamata, strumenti=STRUMENTI):
    """Valida e applica una chiamata con gli strumenti di chi la fa (chat o
    aiutante). Se non è valida, il mondo non cambia."""
    chiamata = normalizza(chiamata)
    motivo = valida(chiamata, strumenti)
    nome = chiamata["tool"]
    if motivo is None and world.survival:
        if world.finished:
            motivo = "La colonia è estinta. Premi F5 per ricominciare."
        elif nome == "catastrofe":
            motivo = "Le catastrofi sono eventi del mondo."
        elif nome == "cambia_meteo" and chiamata["args"]["evento"] not in STRUMENTI_PARTITA[nome]["evento"]:
            motivo = "Puoi chiedere pioggia o il ritorno al meteo normale."
        elif nome == "ripristina_erba":
            if chiamata["args"]["regione"] not in STRUMENTI_PARTITA[nome]["regione"]:
                motivo = "Indica una regione: nord, sud, est, ovest o centro."
            elif world.last_restore_day == world.day:
                motivo = "Hai già ripristinato l'erba. Il prossimo intervento è disponibile all'alba."
    if motivo:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": motivo}
    esito = AZIONI[nome](world, **chiamata["args"])
    if world.survival and nome == "ripristina_erba" and esito["celle"]:
        world.last_restore_day = world.day
    return {"eseguita": True, "chiamata": chiamata, **esito}


# ---------------------------------------------------------------- per il game loop
def _peso_regione(world, regione):
    """Meteo per stagione della regione: quanto vi ricresce l'erba rispetto al normale."""
    return GRASS_WEATHER_MULTIPLIER[world.meteo[regione]] * world.season_factor(regione)


def totale_di_ricrescita(world):
    """La base giornaliera moltiplicata per la media dei pesi delle regioni."""
    celle = celle_per_regione(world.width)
    media = sum(len(celle[r]) * _peso_regione(world, r) for r in REGIONI) / (world.width ** 2)
    return round(GRASS_REGROWTH * media)


def ricrescita_del_giorno(world):
    """All'alba alcune celle di terra tornano erba. Restituisce quante.

    La stagione e il meteo di ogni regione determinano il totale. Pioggia e prato umido aumentano
    il peso delle celle idonee nell'estrazione.
    """
    meteo = world.meteo
    terra = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS]
    pesi = {r: _peso_regione(world, r) for r in REGIONI}
    if all(peso == 1 for peso in pesi.values()) and not world.wet_tiles:
        scelte = world.rng.sample(terra, min(GRASS_REGROWTH, len(terra)))
    else:
        n = totale_di_ricrescita(world)
        pesate = [
            (cella, pesi[regione_di(*cella, world.width)]
             * (PESO_PRATO_UMIDO if cella in world.wet_tiles else 1))
            for cella in terra
        ]
        pesate = [(cella, peso) for cella, peso in pesate if peso > 0]
        # estrazione pesata senza ripetizioni: chiave casuale u^(1/peso), si tengono le più alte
        chiavi = [(world.rng.random() ** (1 / peso), cella) for cella, peso in pesate]
        scelte = [cella for _, cella in sorted(chiavi, reverse=True)[:n]]
    for x, y in scelte:
        world.tiles[y][x] = Terrain.TALL_GRASS
    if scelte:
        world.terrain_version += 1
    sparsa = ricrescita_sparsa(world) if getattr(world, "survival", False) else 0
    if getattr(world, "survival", False):
        nascono_carote(world)
    return len(scelte) + ricrescita_riva(world) + ricrescita_concime(world) + sparsa


RAGGIO_RIVA = 3        # celle di distanza dall'acqua (anche in diagonale)
PROBABILITA_RIVA = 0.25  # probabilità di ricrescita all'alba con meteo normale e fattore di stagione 1


def celle_di_riva(world):
    """Le celle di erba bassa entro RAGGIO_RIVA celle da un'acqua qualsiasi."""
    lato, r = world.width, RAGGIO_RIVA
    riva = set()
    for y, riga in enumerate(world.tiles):
        for x, tile in enumerate(riga):
            if tile is not Terrain.WATER:
                continue
            for ny in range(max(0, y - r), min(lato, y + r + 1)):
                for nx in range(max(0, x - r), min(lato, x + r + 1)):
                    if world.tiles[ny][nx] is Terrain.SHORT_GRASS:
                        riva.add((nx, ny))
    return sorted(riva)


CERCHI_ERBA = 5          # cerchi d'erba al giorno su tutta la mappa, nella sfida
RAGGIO_CERCHIO_ERBA = 3  # 29 celle per cerchio


def ricrescita_sparsa(world):
    """Solo nella sfida: all'alba nascono in media CERCHI_ERBA cerchi d'erba di
    raggio 3 in punti a caso della mappa. Ogni regione ne riceve in proporzione
    alla sua area e al fattore della sua stagione (il doppio in primavera, quasi
    nessuno d'inverno). Nel cerchio l'erba bassa torna alta; acqua e terra
    sterile non cambiano. Sono macchie d'erba lontane dall'acqua che danno ai
    conigli un motivo per spostarsi. Restituisce quante celle sono ricresciute."""
    r = RAGGIO_CERCHIO_ERBA
    cerchio = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    n = 0
    for regione, celle in celle_per_regione(world.width).items():
        attesi = CERCHI_ERBA * len(celle) / world.width ** 2 * world.season_factor(regione)
        quanti = int(attesi) + (world.rng.random() < attesi - int(attesi))
        for _ in range(quanti):
            cx, cy = world.rng.choice(celle)
            for dx, dy in cerchio:
                x, y = cx + dx, cy + dy
                if world.in_bounds(x, y) and world.tiles[y][x] is Terrain.SHORT_GRASS:
                    world.tiles[y][x] = Terrain.TALL_GRASS
                    n += 1
    if n:
        world.terrain_version += 1
    return n


CAROTE_AL_GIORNO = 1   # nella sfida: rare
PASSI_CAROTA = 5       # chi mangia una carota non consuma cibo per 5 passi


def nascono_carote(world):
    """All'alba nascono CAROTE_AL_GIORNO carote su celle d'erba a caso (non acqua,
    non terra sterile, non dove ce n'è già una). Restano finché qualcuno le mangia."""
    for _ in range(CAROTE_AL_GIORNO):
        for _ in range(20):   # qualche tentativo per trovare una cella d'erba
            x, y = world.rng.randrange(world.width), world.rng.randrange(world.height)
            if world.tiles[y][x] in (Terrain.TALL_GRASS, Terrain.SHORT_GRASS) and (x, y) not in world.carote:
                world.carote.add((x, y))
                world.terrain_version += 1
                break


def mangia_carota(world, rabbit):
    """Il coniglio mangia la carota della sua cella: per PASSI_CAROTA passi non consuma cibo."""
    world.carote.discard(rabbit.position)
    world.terrain_version += 1
    rabbit.carrot_until = world.tick + PASSI_CAROTA - 1   # 5 passi, contando questo


def ricrescita_riva(world):
    """Vicino all'acqua l'erba ricresce in fretta: all'alba ogni cella di erba
    bassa della riva torna alta con probabilità PROBABILITA_RIVA, moltiplicata
    per il fattore di stagione e per il meteo della sua regione (pioggia × 2,
    siccità × 0,3, inverno × 0). Si aggiunge alla ricrescita normale.
    Restituisce quante celle sono ricresciute."""
    n = 0
    for x, y in celle_di_riva(world):
        p = PROBABILITA_RIVA * _peso_regione(world, regione_di(x, y, world.width))
        if world.rng.random() < p:
            world.tiles[y][x] = Terrain.TALL_GRASS
            n += 1
    if n:
        world.terrain_version += 1
    return n


def consumo_fame(world, rabbit):
    """I punti di cibo che il coniglio consuma in questo passo."""
    regione = regione_di(rabbit.x, rabbit.y, world.width)
    if rabbit.position in getattr(world, "tane", ()):
        return 0   # nella tana non si consuma cibo
    if world.tick <= rabbit.carrot_until:
        return 0   # dopo una carota, PASSI_CAROTA passi senza consumare cibo
    consumo = WINTER_HUNGER_PER_TICK if world.meteo[regione] == "inverno" else HUNGER_PER_TICK
    if in_letargo(world, rabbit):
        consumo = round(consumo * FAME_IN_LETARGO)
    return consumo
