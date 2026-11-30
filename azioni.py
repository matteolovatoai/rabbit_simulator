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


GUADO_OGNI = 16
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


NUMERO_SORGENTI = 6
DISTANZA_SORGENTI = 15   # distanza minima fra due sorgenti (in celle, anche in diagonale)


def _celle_sorgenti(world, regione):
    """NUMERO_SORGENTI celle d'acqua singole, in punti a caso della regione,
    distanti almeno DISTANZA_SORGENTI fra loro: ognuna fa crescere l'erba
    intorno (ricrescita_riva) senza tagliare la strada ai conigli."""
    candidate = [(x, y) for x, y in celle_di(regione, world.width)
                 if world.tiles[y][x] is not Terrain.WATER]
    world.rng.shuffle(candidate)
    scelte = []
    for x, y in candidate:
        if all(max(abs(x - a), abs(y - b)) >= DISTANZA_SORGENTI for a, b in scelte):
            scelte.append((x, y))
            if len(scelte) == NUMERO_SORGENTI:
                break
    return scelte


def crea_acqua(world, forma, regione):
    """Un fiume, un lago o delle sorgenti nella regione. I conigli sulle celle
    che diventano acqua annegano (World.set_water, PROGETTO.md sezione 3)."""
    celle = {"fiume": _celle_fiume, "lago": _celle_lago,
             "sorgenti": _celle_sorgenti}[forma](world, regione)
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
        p = PROBABILITA_CONCIME * world.grass_season_factor * GRASS_WEATHER_MULTIPLIER[world.meteo[r]]
        for x, y in celle_di(r, world.width):
            if world.tiles[y][x] is Terrain.SHORT_GRASS and world.rng.random() < p:
                world.tiles[y][x] = Terrain.TALL_GRASS
                n += 1
    if n:
        world.terrain_version += 1
    return n


def in_letargo(world, rabbit):
    """True se il coniglio è in una regione in letargo in questo passo."""
    fine = getattr(world, "letargo_fine", {}).get(regione_di(rabbit.x, rabbit.y, world.width))
    return fine is not None and world.tick <= fine


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe, "crea_acqua": crea_acqua, "letargo": letargo,
          "concime": concime}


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
def totale_di_ricrescita(meteo, lato, fattore_stagione=1.0):
    """La base giornaliera moltiplicata per la media dei pesi del meteo."""
    celle = celle_per_regione(lato)
    media = sum(len(celle[r]) * GRASS_WEATHER_MULTIPLIER[meteo[r]] for r in REGIONI) / (lato * lato)
    return round(GRASS_REGROWTH * media * fattore_stagione)


def ricrescita_del_giorno(world):
    """All'alba alcune celle di terra tornano erba. Restituisce quante.

    Stagione e meteo determinano il totale. Pioggia e prato umido aumentano
    il peso delle celle idonee nell'estrazione.
    """
    meteo = world.meteo
    terra = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS]
    fattore = world.grass_season_factor
    if all(evento == "normale" for evento in meteo.values()) and not world.wet_tiles:
        scelte = world.rng.sample(terra, min(round(GRASS_REGROWTH * fattore), len(terra)))
    else:
        n = totale_di_ricrescita(meteo, world.width, fattore)
        pesate = [
            (cella, GRASS_WEATHER_MULTIPLIER[meteo[regione_di(*cella, world.width)]]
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
    return len(scelte) + ricrescita_riva(world) + ricrescita_concime(world) + sparsa


RAGGIO_RIVA = 3        # celle di distanza dall'acqua (anche in diagonale)
PROBABILITA_RIVA = 0.5  # probabilità di ricrescita all'alba con meteo normale e fattore di stagione 1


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


ERBA_SPARSA = 40   # celle al giorno nella sfida, per il fattore di stagione


def ricrescita_sparsa(world):
    """Solo nella sfida a mappa vuota: all'alba ERBA_SPARSA celle di erba bassa
    a caso su tutta la mappa (per il fattore di stagione) tornano alte, così
    lontano dall'acqua i prati si riempiono piano e i conigli hanno un motivo
    per allontanarsi dalla riva. Restituisce quante celle sono ricresciute."""
    n = round(ERBA_SPARSA * world.grass_season_factor)
    bassa = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS]
    scelte = world.rng.sample(bassa, min(n, len(bassa)))
    for x, y in scelte:
        world.tiles[y][x] = Terrain.TALL_GRASS
    if scelte:
        world.terrain_version += 1
    return len(scelte)


def ricrescita_riva(world):
    """Vicino all'acqua l'erba ricresce in fretta: all'alba ogni cella di erba
    bassa della riva torna alta con probabilità PROBABILITA_RIVA, moltiplicata
    per il fattore di stagione e per il meteo della sua regione (pioggia × 2,
    siccità × 0,3, inverno × 0). Si aggiunge alla ricrescita normale.
    Restituisce quante celle sono ricresciute."""
    n = 0
    for x, y in celle_di_riva(world):
        p = (PROBABILITA_RIVA * world.grass_season_factor
             * GRASS_WEATHER_MULTIPLIER[world.meteo[regione_di(x, y, world.width)]])
        if world.rng.random() < p:
            world.tiles[y][x] = Terrain.TALL_GRASS
            n += 1
    if n:
        world.terrain_version += 1
    return n


def consumo_fame(world, rabbit):
    """I punti di cibo che il coniglio consuma in questo passo."""
    regione = regione_di(rabbit.x, rabbit.y, world.width)
    consumo = WINTER_HUNGER_PER_TICK if world.meteo[regione] == "inverno" else HUNGER_PER_TICK
    if in_letargo(world, rabbit):
        consumo = round(consumo * FAME_IN_LETARGO)
    return consumo
