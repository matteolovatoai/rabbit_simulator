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
from collections import Counter, deque
from copy import deepcopy
from dataclasses import replace
from functools import lru_cache

from strumenti import POTERI_SFIDA, STRUMENTI, STRUMENTI_PARTITA, normalizza, parametri_evento, valida
from world import (
    GRASS_REGROWTH, GRASS_WEATHER_MULTIPLIER, in_scala, in_scala_area, in_scala_su, HUNGER_PER_DAY, TICKS_PER_DAY, WEATHER_DAYS,
    WINTER_HUNGER_PER_DAY, BucoNero, DeathCause, ImpattoMeteora, MeteoraInVolo, OndataEpidemia,
    Terrain, Tornado, TrattoTornado, World,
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
    celle = (cella for cella in celle_di(regione, world.width) if cella not in world.ombra)
    n = _cambia_terreno(world, celle, Terrain.SHORT_GRASS, Terrain.TALL_GRASS)
    return {"messaggio": f"{n} celle tornano erba ({regione})", "celle": n}


def cambia_meteo(world, evento, regione, durata_giorni=WEATHER_DAYS):
    """Imposta il meteo fino alla scadenza. Normale lo ripristina subito."""
    ultimo_passo = world.tick + durata_giorni * TICKS_PER_DAY
    for r in REGIONI:
        if regione in ("tutto", r):
            world.meteo[r] = evento
            if evento == "normale":
                world.meteo_fine.pop(r, None)
            else:
                world.meteo_fine[r] = ultimo_passo
    durata = "" if evento == "normale" else f" per {durata_giorni} giorni"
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


LARGHEZZA_FIUME = in_scala(5)
RAGGIO_LAGO = in_scala(10)
SPOSTAMENTO_MASSIMO_FIUME = in_scala(8)   # di quante celle il fiume può allontanarsi dal suo asse


GUADO_OGNI = in_scala(25)
LARGHEZZA_GUADO = in_scala(3)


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
    """Un fiume o un lago nella regione, con le montagne escluse.
    I conigli sulle celle che diventano acqua annegano."""
    celle = _celle_fiume(world, regione) if forma == "fiume" else _celle_lago(world, regione)
    annegati_prima = world.deaths[DeathCause.DROWNING]
    nuove = sum(world.set_water(x, y) for x, y in celle)
    annegati = world.deaths[DeathCause.DROWNING] - annegati_prima
    messaggio = f"{forma} ({regione}): {nuove} celle d'acqua, {annegati} conigli annegati"
    if forma == "fiume":
        erba = erba_sulla_riva(world, celle)
        messaggio += f", {erba} celle d'erba sulla riva"
    return {"messaggio": messaggio}


ERBA_RIVA_NUOVA = 0.5   # un fiume nuovo nasce con metà dell'erba bassa della sua riva già alta


def erba_sulla_riva(world, acqua):
    """L'erba bassa entro RAGGIO_RIVA dalle celle d'acqua date torna alta con
    probabilità ERBA_RIVA_NUOVA, subito: i conigli trovano cibo senza aspettare le albe."""
    r, riva = RAGGIO_RIVA, set()
    for x, y in acqua:
        if world.in_bounds(x, y) and world.tiles[y][x] is Terrain.WATER:
            riva.update((nx, ny) for nx in range(x - r, x + r + 1) for ny in range(y - r, y + r + 1))
    n = 0
    for x, y in sorted(riva):
        if (world.in_bounds(x, y) and world.tiles[y][x] is Terrain.SHORT_GRASS
                and (x, y) not in world.ombra and world.rng.random() < ERBA_RIVA_NUOVA):
            world.tiles[y][x] = Terrain.TALL_GRASS
            n += 1
    if n:
        world.terrain_version += 1
    return n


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
        p = PROBABILITA_CONCIME * _peso_regione(world, r)
        for x, y in celle_di(r, world.width):
            if world.tiles[y][x] is Terrain.SHORT_GRASS and (x, y) not in world.ombra and world.rng.random() < p:
                world.tiles[y][x] = Terrain.TALL_GRASS
                n += 1
    if n:
        world.terrain_version += 1
    return n


RAGGIO_TANA = in_scala(4)   # una tana è un cerchio di raggio 4: 49 celle, un coniglio per cella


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
    che ci vivono (a caso se la regione è vuota), fuori da acqua, montagne
    e tane esistenti. Le tane restano per sempre; chi è in una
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
        if all(world.tiles[y][x] not in (Terrain.WATER, Terrain.MOUNTAIN, Terrain.CHASM)
               and (x, y) not in world.tane for x, y in celle):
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


VERSI = {"nord": (0, -1), "sud": (0, 1), "est": (1, 0), "ovest": (-1, 0)}
ACQUA_E_GHIACCIO = (Terrain.WATER, Terrain.ICE)
VELOCITA_TORNADO = 3
COOLDOWN_EVENTI_TICK = TICKS_PER_DAY


def colpisci_conigli(world, celle, causa):
    if not celle:
        return 0
    vivi = []
    for rabbit in world.rabbits:
        if rabbit.position in celle:
            world.record_death(rabbit, causa)
        else:
            vivi.append(rabbit)
    morti = len(world.rabbits) - len(vivi)
    world.rabbits = vivi
    return morti


def _distanza_quadrata(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _bersagli(world, regione, bersaglio, area_limite=None):
    celle = celle_di(regione, world.width) if area_limite is None else sorted(area_limite)
    x = round(sum(x for x, _ in celle) / len(celle))
    y = round(sum(y for _, y in celle) / len(celle))
    if bersaglio.startswith("bordo_"):
        dx, dy = VERSI[bersaglio.removeprefix("bordo_")]
        if dx:
            x = (min if dx < 0 else max)(cx for cx, _ in celle)
        if dy:
            y = (min if dy < 0 else max)(cy for _, cy in celle)
    elif bersaglio == "vicino_ai_conigli":
        ammesse = set(celle)
        conigli = [c.position for c in world.rabbits if c.position in ammesse]
        if conigli:
            x = round(sum(cx for cx, _ in conigli) / len(conigli))
            y = round(sum(cy for _, cy in conigli) / len(conigli))
    elif bersaglio == "vicino_all_acqua":
        acqua = [(cx, cy) for cy, riga in enumerate(world.tiles) for cx, tile in enumerate(riga)
                 if tile in ACQUA_E_GHIACCIO]
        if acqua:
            x, y = min(acqua, key=lambda cella: _distanza_quadrata(cella, (x, y)))
    return sorted(celle, key=lambda cella: _distanza_quadrata(cella, (x, y)))


def _cambia_tile_evento(world, cella, tile):
    x, y = cella
    if world.tiles[y][x] in (tile, Terrain.MOUNTAIN):
        return
    world.tiles[y][x] = tile
    world.terrain_version += 1
    if tile is not Terrain.ICE:
        world.ghiaccio_fine.pop(cella, None)
    if tile is Terrain.WATER:
        world.fuoco_fine.pop(cella, None)
        world.acqua_iniziale_alterata.discard(cella)
    elif cella in world.acqua_iniziale:
        world.acqua_iniziale_alterata.add(cella)


def _fascia_tornado(world, x, y, dx, dy, larghezza, ferma_al_lago, area_limite=None):
    inizio = -(larghezza // 2)
    posizione, verso, dimensione = (y, dx, world.height) if dx else (x, -dy, world.width)
    primo = posizione + verso * inizio
    ultimo = posizione + verso * (inizio + larghezza - 1)
    celle = range(max(0, min(primo, ultimo)), min(dimensione, max(primo, ultimo) + 1))
    fascia = {(x, c) for c in celle} if dx else {(c, y) for c in celle}
    if area_limite is not None:
        fascia.intersection_update(area_limite)
    if ferma_al_lago and any(world.tiles[cy][cx] in ACQUA_E_GHIACCIO for cx, cy in fascia):
        return set()
    return fascia


def _passo_tornado(world, vortice):
    """Applica tutte le sezioni attraversate nel tick, senza saltare celle."""
    morti = 0
    dx, dy = vortice.direzione
    # Le fasce di larghezza pari sono centrate a metà tra due celle.
    decentramento = 0.5 if vortice.larghezza % 2 == 0 else 0
    centro_x, centro_y = 0.5 + dy * decentramento, 0.5 - dx * decentramento
    partenza = (vortice.x + centro_x, vortice.y + centro_y)
    arrivo = None
    for _ in range(VELOCITA_TORNADO):
        if not world.in_bounds(vortice.x, vortice.y):
            vortice.tick_rimasti = 0
            break
        fascia = _fascia_tornado(world, vortice.x, vortice.y, dx, dy, vortice.larghezza,
                                 vortice.ferma_al_lago, vortice.area_limite)
        if not fascia:
            vortice.tick_rimasti = 0
            break
        for x, y in fascia - vortice.celle_colpite:
            tile = world.tiles[y][x]
            if tile is Terrain.SHORT_GRASS:
                _cambia_tile_evento(world, (x, y), Terrain.BARREN)
            elif tile in (Terrain.TALL_GRASS, *ACQUA_E_GHIACCIO):
                _cambia_tile_evento(world, (x, y), Terrain.SHORT_GRASS)
        vortice.celle_colpite.update(fascia)
        world.scia_tornado.update(fascia)
        morti += colpisci_conigli(world, fascia, DeathCause.TORNADO)
        arrivo = (vortice.x + centro_x, vortice.y + centro_y)
        vortice.x += dx
        vortice.y += dy
    else:
        vortice.tick_rimasti -= 1
    if arrivo is not None:
        world.tratti_tornado.append(TrattoTornado(partenza, arrivo, vortice.larghezza))
    return morti


def tornado(world, regione, direzione, partenza, larghezza, durata_tick, ferma_al_lago,
            cella=None, area_limite=None):
    x, y = cella if cella is not None else _bersagli(world, regione, partenza, area_limite)[0]
    vortice = Tornado(x, y, VERSI[direzione], larghezza, durata_tick, ferma_al_lago, area_limite=area_limite)
    morti = _passo_tornado(world, vortice)
    if not vortice.celle_colpite:
        raise ValueError("Il vortice tocca già il lago alla partenza. Scegli un altro punto.")
    if vortice.tick_rimasti:
        world.tornado_attivi.append(vortice)
    arresto = ", si ferma al lago" if ferma_al_lago else ""
    return f"Tornado da {regione} verso {direzione}, {larghezza} celle × {durata_tick} tick{arresto}. Morti: {morti}."


def _vicini(cella):
    x, y = cella
    return ((x + dx, y + dy) for dx, dy in VERSI.values())


def _cerchio(centro, raggio, world=None):
    x, y = centro
    sinistra, destra = x - raggio, x + raggio
    alto, basso = y - raggio, y + raggio
    if world is not None:
        sinistra, destra = max(0, sinistra), min(world.width - 1, destra)
        alto, basso = max(0, alto), min(world.height - 1, basso)
    raggio_quadrato = raggio * raggio
    return {(cx, cy) for cy in range(alto, basso + 1) for cx in range(sinistra, destra + 1)
            if _distanza_quadrata((cx, cy), centro) <= raggio_quadrato}


def _accendi(world, celle, durata_tick):
    fine = world.tick + durata_tick
    for x, y in celle:
        tile = world.tiles[y][x]
        if tile is Terrain.ICE:
            _cambia_tile_evento(world, (x, y), Terrain.WATER)
        elif tile not in (Terrain.WATER, Terrain.MOUNTAIN):
            _cambia_tile_evento(world, (x, y), Terrain.BARREN)
            world.fuoco_fine[x, y] = max(fine, world.fuoco_fine.get((x, y), 0))


def _area_fuoco(world, regione, bersaglio, forma, direzione, raggio, risparmia_riva,
                cella=None, area_limite=None):
    protette = _celle_vicine_all_acqua(world) if risparmia_riva else set()
    ostacoli = (Terrain.WATER, Terrain.MOUNTAIN)
    if area_limite is not None:
        colpite = {(x, y) for x, y in area_limite - protette if world.tiles[y][x] not in ostacoli}
        if not colpite:
            raise ValueError("Non ci sono celle da incendiare nell'area indicata.")
        return colpite, {(x, y) for x, y in colpite if world.tiles[y][x] is not Terrain.ICE}
    if cella is None:
        bersagli = _bersagli(world, regione, bersaglio)
        ammesse = set(bersagli) - protette
        centro = next(((x, y) for x, y in bersagli if (x, y) in ammesse
                       and world.tiles[y][x] not in ostacoli), None)
        if centro is None:
            raise ValueError("Non ci sono celle da incendiare con questi vincoli.")
    else:
        x, y = centro = cella
        if centro in protette or world.tiles[y][x] in ostacoli:
            raise ValueError(f"Il fuoco non può partire dalla cella ({x}, {y}): acqua, montagna o riva protetta.")
    if forma == "striscia":
        dx, dy = VERSI[direzione]
        area = {(centro[0] + dx * i, centro[1] + dy * i)
                for i in range(min(raggio + 1, max(world.width, world.height)))}
    else:
        area = _cerchio(centro, raggio, world)
    if cella is None:
        limite = area & ammesse
    else:
        limite = {punto for punto in area - protette if world.in_bounds(*punto)}
    visitate = {centro}
    fronte = deque([centro])
    colpite, fiamme = set(), set()
    while fronte:
        x, y = fronte.popleft()
        tile = world.tiles[y][x]
        if tile in ostacoli:
            continue
        colpite.add((x, y))
        if tile is Terrain.ICE:
            continue
        fiamme.add((x, y))
        for vicino in _vicini((x, y)):
            if vicino in limite and vicino not in visitate:
                visitate.add(vicino)
                fronte.append(vicino)
    return colpite, fiamme


def fuoco(world, regione, bersaglio, forma, direzione, raggio, durata_tick, risparmia_riva,
          cella=None, area_limite=None):
    colpite, fiamme = _area_fuoco(world, regione, bersaglio, forma, direzione, raggio, risparmia_riva,
                                 cella, area_limite)
    _accendi(world, colpite, durata_tick)
    morti = colpisci_conigli(world, fiamme, DeathCause.FIRE)
    riva = ", riva risparmiata" if risparmia_riva else ""
    if area_limite is not None:
        dettaglio = f"{len(colpite)} celle"
    else:
        orientamento = f" verso {direzione}" if forma == "striscia" else ""
        dettaglio = f"{forma}{orientamento}, raggio {raggio}"
    return f"Fuoco a {regione}, {dettaglio}, {durata_tick} tick{riva}. Morti: {morti}."


@lru_cache(maxsize=8)
def _offset_impatto_meteora(diametro):
    # Il centro resta sulla cella scelta anche quando il diametro è pari.
    minimo = -((diametro - 1) // 2)
    lato = range(minimo, minimo + diametro)
    raggio = diametro // 2
    return [(dx, dy) for dy in lato for dx in lato if dx * dx + dy * dy <= raggio * raggio]


def _diametro_massimo_meteora(world, x, y):
    # Il cratere si estende di (diametro - 1) // 2 a sinistra e in alto,
    # e di diametro // 2 a destra e in basso.
    spazio_prima = min(x, y)
    spazio_dopo = min(world.width - 1 - x, world.height - 1 - y)
    return min(2 * spazio_prima + 2, 2 * spazio_dopo + 1)


def _pianifica_meteore(world, regione, bersaglio, numero, raggio, distanza_minima, durata_tick, evita_acqua,
                       diametro=None, cella=None, area_limite=None):
    if diametro is None:
        diametro = 2 * raggio + 1
    if cella is not None and area_limite is None:
        x, y = cella
        massimo = _diametro_massimo_meteora(world, x, y)
        if diametro > massimo:
            raise ValueError(f"L'impatto centrato in ({x}, {y}) supera il bordo. "
                             f"Il diametro massimo in quella cella è {massimo} tile.")
    elif diametro > min(world.width, world.height):
        massimo = min(world.width, world.height)
        raise ValueError(f"Un diametro di {diametro} tile supera la mappa. "
                         f"Il diametro massimo sulla mappa è {massimo} tile.")
    if cella is None:
        bersagli = _bersagli(world, regione, bersaglio, area_limite)
    elif numero == 1:
        bersagli = [cella]
    else:
        vicine = sorted(celle_di(regione, world.width), key=lambda punto: _distanza_quadrata(cella, punto))
        bersagli = [cella, *(punto for punto in vicine if punto != cella)]
    if numero > len(bersagli):
        raise ValueError(f"Non ci sono abbastanza celle per {numero} impatti nell'area indicata.")
    offset = _offset_impatto_meteora(diametro)
    centri, pianificate = [], []
    for x, y in bersagli:
        if area_limite is None and diametro > _diametro_massimo_meteora(world, x, y):
            continue
        if world.tiles[y][x] is Terrain.MOUNTAIN:
            continue
        if any(_distanza_quadrata((x, y), altro) < distanza_minima ** 2 for altro in centri):
            continue
        area = {(x + dx, y + dy) for dx, dy in offset}
        if area_limite is not None:
            area.intersection_update(area_limite)
        if evita_acqua and any(world.tiles[cy][cx] in ACQUA_E_GHIACCIO for cx, cy in area):
            if (x, y) == cella:
                raise ValueError(f"L'impatto centrato in ({x}, {y}) tocca acqua o ghiaccio.")
            continue
        centri.append((x, y))
        pianificate.append(MeteoraInVolo(ImpattoMeteora(x, y, diametro), area, durata_tick, evita_acqua))
        if len(centri) == numero:
            break
    if len(centri) != numero:
        raise ValueError(f"Non trovo spazio per {numero} impatti: riduci il diametro o la distanza minima.")
    return pianificate


def meteore(world, regione, bersaglio, numero, raggio, distanza_minima, durata_tick, evita_acqua,
            diametro=None, cella=None, area_limite=None):
    pianificate = _pianifica_meteore(world, regione, bersaglio, numero, raggio, distanza_minima, durata_tick,
                                   evita_acqua, diametro, cella, area_limite)
    world.meteore_in_volo.extend(pianificate)
    diametro = pianificate[0].impatto.diametro
    return (f"Meteore in arrivo a {regione}: {numero}, diametro {diametro} tile, "
            f"distanza minima {distanza_minima}, fuoco {durata_tick} tick.")


def meteora_globale(world, durata_tick, evita_acqua):
    centro = ImpattoMeteora((world.width - 1) // 2, (world.height - 1) // 2, world.width)
    area = {(x, y) for y in range(world.height) for x in range(world.width)}
    world.meteore_in_volo.append(MeteoraInVolo(centro, area, durata_tick, evita_acqua))
    return f"Meteora globale in arrivo: {world.width} × {world.height} tile."


def aggiorna_meteore(world):
    """Fa avanzare le meteore e applica i danni nel momento dell'impatto."""
    if not world.meteore_in_volo:
        return None
    ancora_in_volo = []
    morti = None
    for meteora in world.meteore_in_volo:
        meteora.tick_rimasti -= 1
        if meteora.tick_rimasti > 0:
            ancora_in_volo.append(meteora)
            continue
        area = {(x, y) for x, y in meteora.area if world.tiles[y][x] is not Terrain.MOUNTAIN}
        if meteora.evita_acqua:
            area = {(x, y) for x, y in area if world.tiles[y][x] not in ACQUA_E_GHIACCIO}
        for cella in area:
            _cambia_tile_evento(world, cella, Terrain.BARREN)
        world.impatti_meteore.update(area)
        world.centri_meteore.append(meteora.impatto)
        morti = (morti or 0) + colpisci_conigli(world, area, DeathCause.METEOR)
        if meteora.durata_fuoco:
            _accendi(world, area, meteora.durata_fuoco)
    world.meteore_in_volo = ancora_in_volo
    return morti


GRAVITA_EPIDEMIA = {"lieve": 0.2, "media": 0.5, "grave": 0.75}


def _ondata_epidemia(world, ondata):
    area = ondata.area_limite
    if area is None:
        area = set(celle_di(ondata.regione, world.width))
    colpiti = [c for c in world.rabbits
               if c.position in area
               and not (ondata.risparmia_letargo and in_letargo(world, c))
               and world.rng.random() < GRAVITA_EPIDEMIA[ondata.gravita]]
    if ondata.effetto == "letale":
        esito = colpisci_conigli(world, {c.position for c in colpiti}, DeathCause.EPIDEMIC)
    else:
        fine = ondata.tick + ondata.durata_tick
        for coniglio in colpiti:
            if ondata.effetto == "disorientamento":
                coniglio.disorientato_fino = max(coniglio.disorientato_fino, fine)
            else:
                coniglio.inappetente_fino = max(coniglio.inappetente_fino, fine)
        esito = len(colpiti)
    world.ultima_ondata = (world.tick, ondata.regione, esito)
    world.ultimo_effetto_epidemia = ondata.effetto
    return esito


def epidemia(world, regione, gravita, ondate, risparmia_letargo, area_limite=None,
             effetto="letale", durata_tick=8):
    if ondate > 1:
        world.ondate_epidemia.append(
            OndataEpidemia(world.tick + TICKS_PER_DAY, regione, gravita, risparmia_letargo,
                           area_limite, effetto, durata_tick, ondate - 1)
        )
    prima = OndataEpidemia(world.tick + 1, regione, gravita, risparmia_letargo, area_limite, effetto, durata_tick)
    colpiti = _ondata_epidemia(world, prima)
    letargo = ", letargo risparmiato" if risparmia_letargo else ""
    label = "Morti" if effetto == "letale" else "Contagiati"
    return f"Epidemia {gravita} ({effetto}) a {regione}, ondate: {ondate}{letargo}. {label} alla prima: {colpiti}."


def _area_ghiaccio(world, regione, bersaglio, porzione, massimo_celle, cella=None, area_limite=None):
    if area_limite is not None:
        bacino = {(x, y) for x, y in area_limite if world.tiles[y][x] in ACQUA_E_GHIACCIO}
        if not bacino:
            raise ValueError(f"Non c'è acqua a {regione} da congelare.")
        centro = _bersagli(world, regione, bersaglio, bacino)[0]
    elif cella is None:
        bersagli = _bersagli(world, regione, bersaglio)
        centro = next(((x, y) for x, y in bersagli if world.tiles[y][x] in ACQUA_E_GHIACCIO), None)
        if centro is None:
            raise ValueError(f"Non c'è acqua a {regione} da congelare.")
    else:
        x, y = centro = cella
        if world.tiles[y][x] not in ACQUA_E_GHIACCIO:
            raise ValueError(f"La cella ({x}, {y}) non appartiene a uno specchio d'acqua.")
    if area_limite is None:
        bacino = {centro}
        fronte = deque([centro])
        while fronte:
            for x, y in _vicini(fronte.popleft()):
                if world.in_bounds(x, y) and (x, y) not in bacino and world.tiles[y][x] in ACQUA_E_GHIACCIO:
                    bacino.add((x, y))
                    fronte.append((x, y))
    if porzione != "tutto":
        dx, dy = VERSI[porzione]
        proiezioni = [dx * x + dy * y for x, y in bacino]
        mezzo = (min(proiezioni) + max(proiezioni)) / 2
        bacino = {(x, y) for x, y in bacino if dx * x + dy * y >= mezzo}
    return sorted(bacino, key=lambda cella: (_distanza_quadrata(centro, cella), cella))[:massimo_celle]


def ghiaccio(world, regione, bersaglio, porzione, durata_giorni, massimo_celle, cella=None,
             area_limite=None):
    area = _area_ghiaccio(world, regione, bersaglio, porzione, massimo_celle, cella, area_limite)
    fine = world.tick + durata_giorni * TICKS_PER_DAY
    for cella in area:
        _cambia_tile_evento(world, cella, Terrain.ICE)
        world.ghiaccio_fine[cella] = max(fine, world.ghiaccio_fine.get(cella, 0))
    return f"Ghiaccio a {regione}, porzione {porzione}: {len(area)} celle per {durata_giorni} giorni."


EVENTI_DIVINI = {"tornado": tornado, "fuoco": fuoco, "meteore": meteore,
                 "epidemia": epidemia, "ghiaccio": ghiaccio}


def _area_rimozione_erba(world, regione, raggio, cella, area_limite=None):
    if area_limite is not None:
        return area_limite
    if regione == "tutto":
        return celle_di(regione, world.width)
    centro = cella if cella is not None else _bersagli(world, regione, "centro")[0]
    return _cerchio(centro, raggio, world)


def rimuovi_erba(world, regione, raggio, cella=None, area_limite=None):
    area = _area_rimozione_erba(world, regione, raggio, cella, area_limite)
    rimosse = sum(_cambia_terreno(world, area, terreno, Terrain.BARREN)
                  for terreno in (Terrain.SHORT_GRASS, Terrain.TALL_GRASS))
    return f"Erba rimossa da {rimosse} celle ({regione})."


def siccita(world, regione, area_limite=None, durata_giorni=WEATHER_DAYS):
    if area_limite is None:
        return cambia_meteo(world, "siccita", regione, durata_giorni)["messaggio"]
    fine = world.tick + durata_giorni * TICKS_PER_DAY
    world.siccita_fine.update(dict.fromkeys(area_limite, fine))
    return f"Siccità per {durata_giorni} giorni su {len(area_limite)} celle."


def _area_nuovo_evento(world, nome, p):
    regione = p["regione"]
    cella = p.get("cella")
    limite = p.get("area_limite")
    if nome in ("lava", "buco_nero", "voragine"):
        candidati = (cella,) if cella is not None else _bersagli(
            world, regione, p.get("partenza", p.get("bersaglio", "centro")), limite
        )
        centro = candidati[0]
        if nome == "buco_nero":
            centro = next((punto for punto in candidati if world.is_free(*punto, frozenset())), None)
            if centro is None:
                raise ValueError("Il nucleo del buco nero deve essere su una cella percorribile.")
            if limite is not None:
                return centro, limite
            if p["larghezza"] is not None:
                x, y = centro
                larghezza, altezza = p["larghezza"], p["altezza"]
                sinistra = x - (larghezza - 1) // 2
                alto = y - (altezza - 1) // 2
                if cella is None:
                    sinistra = max(0, min(sinistra, world.width - larghezza))
                    alto = max(0, min(alto, world.height - altezza))
                area = [(cx, cy)
                        for cy in range(max(0, alto), min(world.height, alto + altezza))
                        for cx in range(max(0, sinistra), min(world.width, sinistra + larghezza))]
            else:
                area = _cerchio(centro, p["raggio"], world)
        elif nome == "voragine" and limite is not None:
            area = limite
        else:
            dx, dy = VERSI[p["direzione"]]
            lunghezza = p["durata_tick"] if nome == "lava" else p["lunghezza"]
            x, y = centro
            if nome == "lava":
                while world.in_bounds(x, y) and world.tiles[y][x] is Terrain.MOUNTAIN:
                    x, y = x + dx, y + dy
            area = [(x + i * dx, y + i * dy) for i in range(min(lunghezza, max(world.width, world.height)))]
        area = tuple(c for c in area if world.in_bounds(*c) and (limite is None or c in limite))
        if nome == "lava":
            ostacolo = next((i for i, (x, y) in enumerate(area) if world.tiles[y][x] is Terrain.MOUNTAIN),
                            len(area))
            area = area[:ostacolo]
            if not area:
                raise ValueError("La lava non ha celle percorribili nella direzione indicata.")
        if nome == "voragine":
            area = tuple((x, y) for x, y in area if world.is_free(x, y, frozenset()))
        return centro, area
    if limite is not None:
        return None, limite
    raggio = p.get("raggio")
    if raggio is None and nome == "distruggi_carote" and p["bersaglio"] != "centro":
        raggio = RAGGIO_RIVA
    if raggio is not None:
        centro = cella or _bersagli(world, regione, p.get("bersaglio", "centro"))[0]
        return centro, _cerchio(centro, raggio, world)
    return cella, (cella,) if cella is not None else celle_di(regione, world.width)


def _tane_colpite(world, area):
    bersaglio = set(area)
    centri = []
    celle_colpite = world.tane & bersaglio
    for centro in getattr(world, "tane_centri", ()):
        celle_tana = _cerchio(centro, RAGGIO_TANA)
        if celle_tana & bersaglio:
            centri.append(centro)
            celle_colpite.update(celle_tana & world.tane)
    return centri, celle_colpite


def _crolla_tane(world, area):
    centri, celle = _tane_colpite(world, area)
    world.tane.difference_update(celle)
    if centri:
        world.tane_centri = [cella for cella in world.tane_centri if cella not in centri]
    return centri, celle


def collega_portali(world, primo, secondo):
    if world.finished:
        raise ValueError("La colonia è estinta. Premi F5 per ricominciare.")
    if primo == secondo:
        raise ValueError("Scegli una cella diversa per il secondo portale.")
    for cella in (primo, secondo):
        valida_cella_portale(world, cella)
    world.portali.update({primo: secondo, secondo: primo})


def valida_cella_portale(world, cella):
    if cella in world.portali or not world.is_free(*cella, frozenset()):
        raise ValueError("Scegli una cella percorribile senza portali.")


RAGGIO_PORTALE = in_scala(5)   # l'aiutante guarda un quadrato di 11 x 11 celle attorno a ogni varco


def _celle_portale(world, regione):
    """Le celle della regione dove si può aprire un varco."""
    return [c for c in celle_di(regione, world.width)
            if c not in world.portali and world.is_free(*c, frozenset())]


def portale(world, da, a):
    """Il portale dell'aiutante: due varchi collegati (collega_portali), come
    quelli che il giocatore posa con due clic. L'ingresso va nella cella libera
    della regione `da` con più conigli attorno (entro RAGGIO_PORTALE), l'uscita
    nella cella libera della regione `a` con più erba alta attorno. Chi passa
    sull'ingresso esce nell'altra regione (World.sposta_coniglio) e viceversa;
    all'apertura i conigli attorno all'ingresso passano subito (_attraversano).
    Serve a dividere una colonia ammassata. I portali restano per sempre."""
    r, lato = RAGGIO_PORTALE, world.width
    conigli = [c for c in world.rabbits if regione_di(c.x, c.y, lato) == da]
    ingressi, uscite = _celle_portale(world, da), _celle_portale(world, a)
    if not conigli or not ingressi or not uscite:
        return {"messaggio": f"nessun posto per un portale ({da} → {a})"}
    vicini = Counter()
    for c in conigli:
        for y in range(c.y - r, c.y + r + 1):
            for x in range(c.x - r, c.x + r + 1):
                vicini[(x, y)] += 1
    # somme prefisse dell'erba alta: quanta erba c'è in un quadrato in tempo costante
    somme = [[0] * (lato + 1) for _ in range(lato + 1)]
    for y in range(lato):
        for x in range(lato):
            somme[y + 1][x + 1] = (somme[y][x + 1] + somme[y + 1][x] - somme[y][x]
                                   + (world.tiles[y][x] is Terrain.TALL_GRASS))

    def erba(x, y):
        x0, y0, x1, y1 = max(0, x - r), max(0, y - r), min(lato, x + r + 1), min(lato, y + r + 1)
        return somme[y1][x1] - somme[y0][x1] - somme[y1][x0] + somme[y0][x0]

    ingresso = max(ingressi, key=lambda c: (vicini[c], -c[1], -c[0]))
    uscita = max(uscite, key=lambda c: (erba(*c), -c[1], -c[0]))
    collega_portali(world, ingresso, uscita)
    world.terrain_version += 1
    spostati = _attraversano(world, ingresso, uscita)
    return {"messaggio": f"portale {da} {ingresso} → {a} {uscita}: {spostati} conigli passano subito, "
                         f"{erba(*uscita)} celle d'erba vicino all'uscita"}


def _attraversano(world, ingresso, uscita):
    """All'apertura i conigli entro RAGGIO_PORTALE dall'ingresso passano subito
    dall'altra parte: escono sulle celle libere più vicine all'uscita."""
    r = RAGGIO_PORTALE
    vicini = [c for c in world.rabbits
              if abs(c.x - ingresso[0]) <= r and abs(c.y - ingresso[1]) <= r]
    occupate = {c.position for c in world.rabbits}
    coda, viste, libere = deque([uscita]), {uscita}, []
    while coda and len(libere) < len(vicini):
        cella = coda.popleft()
        if cella not in occupate and cella not in world.portali:
            libere.append(cella)
        for v in _vicini(cella):
            if v not in viste and world.is_free(*v, frozenset()):
                viste.add(v)
                coda.append(v)
    for coniglio, cella in zip(vicini, libere):
        occupate.discard(coniglio.position)
        coniglio.x, coniglio.y = cella
        occupate.add(cella)
    return min(len(vicini), len(libere))


def _applica_nuovo_evento(world, nome, p, effetti_grafici=None):
    centro, area = _area_nuovo_evento(world, nome, p)
    if nome == "distruggi_carote":
        distrutte = world.carote.intersection(area)
        world.carote.difference_update(distrutte)
        return f"Carote distrutte: {len(distrutte)}."
    if nome == "terremoto":
        centri, celle = _crolla_tane(world, area)
        if effetti_grafici is not None and area:
            if centro is None:
                centro = tuple(sum(cella[i] for cella in area) / len(area) for i in range(2))
            effetti_grafici.append((nome, centro, tuple(sorted(centri or celle)), ()))
        return f"Terremoto: {len(centri)} tane crollate, {len(celle)} celle di riparo perse."
    if nome == "ombra_permanente":
        if effetti_grafici is not None:
            area_set = set(area)
            celle = area_set - world.ombra if p["attiva"] else area_set & world.ombra
            if celle:
                effetti_grafici.append((nome, None, tuple(sorted(celle)), ()))
        if p["attiva"]:
            world.ombra.update(area)
        else:
            world.ombra.difference_update(area)
        world.terrain_version += 1
        return f"Ombra {'attivata' if p['attiva'] else 'revocata'} su {len(area)} celle."
    if nome == "voragine":
        if effetti_grafici is not None and area:
            sequenza = area
            if p.get("area_limite") is not None:
                sequenza = tuple(sorted(area, key=lambda cella: (_distanza_quadrata(cella, centro), cella)))
            terreno_precedente = tuple(world.tiles[y][x] for x, y in sequenza)
            effetti_grafici.append((nome, centro, sequenza, terreno_precedente))
        for cella in area:
            _cambia_tile_evento(world, cella, Terrain.CHASM)
        world.carote.difference_update(area)
        _crolla_tane(world, area)
        morti = colpisci_conigli(world, area, DeathCause.CHASM)
        return f"Voragine su {len(area)} celle. Morti: {morti}."
    if nome == "buco_nero":
        world.buchi_neri.append(BucoNero(centro, frozenset(area), world.tick + p["durata_tick"]))
        return f"Buco nero aperto in {centro} per {p['durata_tick']} tick."
    world.colate.append(deque(area))
    return f"Colata di lava in arrivo: {len(area)} celle verso {p['direzione']}."


NUOVI_EVENTI = {"distruggi_carote", "terremoto", "ombra_permanente", "voragine", "buco_nero", "lava"}


def bersaglia_comando_divino(world, chiamata, cella):
    """Trasforma il punto scelto dal giocatore nel bersaglio del comando."""
    x, y = cella
    if not world.in_bounds(x, y):
        raise ValueError("Scegli una cella sulla mappa.")
    nome = chiamata["tool"]
    args = chiamata["args"].copy()
    if args.keys() & {"x_fine", "y_fine"}:
        parametri_evento(nome, args, poteri_distruttivi=True)
        args.update(x_fine=x + args["x_fine"] - args["x"], y_fine=y + args["y_fine"] - args["y"])
        args.update(x=x, y=y)
    elif args.get("regione") == "tutto" or (nome == "meteore" and args.get("diametro") == world.width):
        pass  # Mantiene il bersaglio globale indicato nel comando.
    else:
        regione = regione_di(x, y, world.width)
        if args.get("regione", regione) != regione:
            raise ValueError(f"Scegli una cella nella regione autorizzata ({args['regione']}).")
        regionale = (
            nome == "cambia_meteo" or (nome in ("siccita", "epidemia") and "x" not in args)
            or ("regione" in args and "x" not in args and (
                nome == "ombra_permanente" or args.get("intera_regione")
                or (nome == "ghiaccio" and args.get("porzione", "tutto") == "tutto")
                or (nome in ("terremoto", "distruggi_carote") and "raggio" not in args
                    and args.get("bersaglio", "centro") == "centro")
            ))
        )
        if regionale:
            args.pop("x", None)
            args.pop("y", None)
            args.update(regione=regione)
        else:
            args.update(x=x, y=y)
    return {"tool": nome, "args": args}


def parametri_divini_tecnici(chiamata, poteri_distruttivi, lato):
    """Validazione dei parametri senza mutare né consultare lo stato del mondo."""
    if not isinstance(chiamata, dict) or not isinstance(chiamata.get("tool"), str):
        raise ValueError("Chiamata non valida.")
    nome, args = chiamata["tool"], chiamata.get("args")
    if nome not in (POTERI_SFIDA if poteri_distruttivi else EVENTI_DIVINI):
        raise ValueError(f"Strumento sconosciuto: {nome}.")
    globale = False
    if poteri_distruttivi and isinstance(args, dict):
        globale = nome == "meteore" and "x_fine" not in args and (
            args.get("diametro") == lato
            or (args.get("regione") == "tutto" and args.get("numero", 1) == 1
                and not args.keys() & {"x", "diametro", "raggio"})
        )
        if globale:
            # Un impatto globale ha già un centro e una sola area bersaglio.
            args = {**args, "regione": "tutto"}
            args.pop("raggio", None)
            args.pop("distanza_minima", None)
        elif nome == "rimuovi_erba" and args.get("regione") == "tutto":
            args = {arg: valore for arg, valore in args.items() if arg != "raggio"}
    parametri = parametri_evento(nome, args, poteri_distruttivi)
    if globale and parametri["numero"] != 1:
        raise ValueError("Per un impatto globale indica una sola meteora.")
    for arg in ("x", "y", "x_fine", "y_fine"):
        if parametri.get(arg) is not None and not 0 <= parametri[arg] < lato:
            raise ValueError(f"{arg}: coordinata fuori dalla mappa.")
    if nome == "cambia_meteo" and parametri["regione"] is None and parametri["x"] is None:
        raise ValueError("Indica una regione o le coordinate per cambiare il meteo.")
    return parametri, globale


def _parametri_comando_divino(world, chiamata, poteri_distruttivi):
    nome, args = chiamata["tool"], chiamata["args"]
    parametri, globale = parametri_divini_tecnici(chiamata, poteri_distruttivi, world.width)
    if nome == "portale":
        return parametri, False, None
    x, y = parametri.pop("x"), parametri.pop("y")
    if nome == "cambia_meteo":
        if x is not None:
            if not world.in_bounds(x, y):
                raise ValueError(f"La cella ({x}, {y}) è fuori dalla mappa.")
            parametri["regione"] = regione_di(x, y, world.width)
        if parametri["regione"] is None:
            raise ValueError("Indica una regione o le coordinate per cambiare il meteo.")
        return parametri, False, None
    x_fine, y_fine = parametri.pop("x_fine", None), parametri.pop("y_fine", None)
    cella = None
    if x is not None:
        if not world.in_bounds(x, y):
            raise ValueError(f"La cella ({x}, {y}) è fuori dalla mappa.")
        cella = (x, y)
        if not globale and x_fine is None:
            parametri["regione"] = regione_di(x, y, world.width)
            if nome not in ("epidemia", "siccita"):
                parametri["cella"] = cella
    if x_fine is not None:
        if not world.in_bounds(x_fine, y_fine):
            raise ValueError(f"La cella ({x_fine}, {y_fine}) è fuori dalla mappa.")
        area = frozenset((cx, cy) for cy in range(min(y, y_fine), max(y, y_fine) + 1)
                         for cx in range(min(x, x_fine), max(x, x_fine) + 1))
        parametri.update(regione="area selezionata", area_limite=area)
    elif poteri_distruttivi and cella is not None and not globale and nome not in NUOVI_EVENTI:
        estensione = {"fuoco": {"raggio", "forma"}, "meteore": {"raggio", "diametro", "numero"},
                      "ghiaccio": {"porzione", "massimo_celle"},
                      "tornado": {"larghezza", "durata_tick"}, "rimuovi_erba": {"raggio"}}
        if not args.keys() & estensione.get(nome, set()):
            parametri["area_limite"] = frozenset((cella,))
            if nome == "meteore":
                parametri["diametro"] = 1
    elif poteri_distruttivi:
        regione = parametri["regione"]
        ghiaccio_regionale = nome == "ghiaccio" and (
            regione == "tutto" or ("regione" in args and parametri["porzione"] == "tutto")
        )
        fuoco_globale = nome == "fuoco" and regione == "tutto" and not args.keys() & {"raggio", "forma"}
        buco_nero_regionale = nome == "buco_nero" and (
            parametri["intera_regione"] or (regione == "tutto" and not args.keys() & {"raggio", "larghezza"})
        )
        if ghiaccio_regionale or fuoco_globale or buco_nero_regionale:
            parametri["area_limite"] = frozenset(celle_di(regione, world.width))
    if nome == "tornado" and poteri_distruttivi and (x_fine is not None or parametri["regione"] == "tutto"):
        sx, dx = sorted((x, x_fine)) if x_fine is not None else (0, world.width - 1)
        alto, basso = sorted((y, y_fine)) if y_fine is not None else (0, world.height - 1)
        vx, vy = VERSI[parametri["direzione"]]
        larghezza, altezza = dx - sx + 1, basso - alto + 1
        viaggio, fascia = (larghezza, altezza) if vx else (altezza, larghezza)
        if "larghezza" not in args:
            parametri["larghezza"] = fascia
        if "durata_tick" not in args:
            parametri["durata_tick"] = (viaggio + VELOCITA_TORNADO - 1) // VELOCITA_TORNADO
        if "partenza" not in args and "cella" not in parametri:
            if vx:
                parametri["cella"] = (sx if vx > 0 else dx, alto + (altezza - int(vx < 0)) // 2)
            else:
                parametri["cella"] = (sx + (larghezza - int(vy > 0)) // 2, alto if vy > 0 else basso)
    return parametri, globale, cella


def anteprima_comandi_divini(world, chiamate):
    """Unione delle celle bersaglio, secondo lo stato attuale del mondo."""
    if len(chiamate) > 1:
        world = deepcopy(world)  # I comandi precedenti possono spostare i bersagli di quelli successivi.
    area = set()
    for i, chiamata in enumerate(chiamate):
        nome = chiamata["tool"]
        p, globale, cella = _parametri_comando_divino(world, chiamata, True)
        if nome == "portale":
            continue
        regione = p["regione"]
        area_limite = p.get("area_limite")
        if nome in NUOVI_EVENTI:
            _, celle = _area_nuovo_evento(world, nome, p)
            area.update(celle)
            if nome in ("terremoto", "voragine"):
                area.update(_tane_colpite(world, celle)[1])
        elif globale or nome in ("epidemia", "siccita", "cambia_meteo"):
            area.update(celle_di(regione, world.width) if area_limite is None else area_limite)
        elif nome == "meteore":
            for meteora in _pianifica_meteore(world, **p):
                area.update(meteora.area)
        elif nome == "rimuovi_erba":
            area.update(_area_rimozione_erba(world, regione, p["raggio"], cella, area_limite))
        elif nome == "fuoco":
            p.pop("durata_tick")
            colpite, _ = _area_fuoco(world, **p)
            area.update(colpite)
        elif nome == "ghiaccio":
            p.pop("durata_giorni")
            area.update(_area_ghiaccio(world, **p))
        elif nome == "tornado":
            x, y = p.get("cella") or _bersagli(world, regione, p["partenza"], area_limite)[0]
            dx, dy = VERSI[p["direzione"]]
            for _ in range(p["durata_tick"] * VELOCITA_TORNADO):
                if not world.in_bounds(x, y):
                    break
                fascia = _fascia_tornado(world, x, y, dx, dy, p["larghezza"], p["ferma_al_lago"], area_limite)
                if not fascia:
                    break
                area.update(fascia)
                x, y = x + dx, y + dy
        if i < len(chiamate) - 1:
            esito = esegui_comando_divino(world, chiamata, poteri_distruttivi=True)
            if not esito["eseguita"]:
                raise ValueError(esito["messaggio"])
            if world.finished:
                break
    return area


def esegui_comando_divino(world, chiamata, *, poteri_distruttivi=False, effetti_grafici=None):
    if (not isinstance(chiamata, dict) or not isinstance(chiamata.get("tool"), str)
            or not isinstance(chiamata.get("args"), dict)):
        return {"eseguita": False, "chiamata": chiamata, "messaggio": "Chiamata o argomenti non validi."}
    nome = chiamata["tool"]
    if not poteri_distruttivi and nome not in EVENTI_DIVINI:
        return esegui(world, chiamata, STRUMENTI_PARTITA)
    try:
        if world.finished:
            raise ValueError("La colonia è estinta. Premi F5 per ricominciare.")
        parametri, globale, cella = _parametri_comando_divino(world, chiamata, poteri_distruttivi)
        if not poteri_distruttivi:
            rimasti = world.cooldown_eventi_fine.get(nome, world.tick) - world.tick
            if rimasti > 0:
                raise ValueError(f"{nome.capitalize()} in ricarica. Tick rimanenti: {rimasti}.")
        if globale:
            messaggio = meteora_globale(world, parametri["durata_tick"], parametri["evita_acqua"])
        elif nome == "siccita":
            messaggio = siccita(world, **parametri)
        elif nome == "cambia_meteo":
            messaggio = cambia_meteo(world, **parametri)["messaggio"]
        elif nome == "portale":
            messaggio = "Clicca la prima cella del portale."
        elif nome in NUOVI_EVENTI:
            messaggio = _applica_nuovo_evento(world, nome, parametri, effetti_grafici)
        else:
            azione = rimuovi_erba if nome == "rimuovi_erba" else EVENTI_DIVINI[nome]
            messaggio = azione(world, **parametri)
    except ValueError as errore:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": str(errore)}
    if not poteri_distruttivi:
        world.cooldown_eventi_fine[nome] = world.tick + COOLDOWN_EVENTI_TICK
    if cella is not None and not globale and "x_fine" not in chiamata["args"]:
        messaggio += f" Coordinate ({cella[0]}, {cella[1]})."
    return {"eseguita": True, "chiamata": chiamata, "messaggio": messaggio}


def _avanza_lava(world):
    world.lava_attiva.clear()
    for percorso in world.colate:
        cella = x, y = percorso.popleft()
        if world.tiles[y][x] is Terrain.MOUNTAIN:
            percorso.clear()
            continue
        _cambia_tile_evento(world, cella, Terrain.BARREN)
        world.carote.discard(cella)
        world.lava_attiva.add(cella)
    world.colate = [percorso for percorso in world.colate if percorso]
    colpisci_conigli(world, world.lava_attiva, DeathCause.LAVA)


def _attrazione_buchi_neri(world):
    for buco in world.buchi_neri:
        colpisci_conigli(world, {buco.centro}, DeathCause.BLACK_HOLE)
        occupate = {c.position for c in world.rabbits}
        candidati = sorted(world.rabbits, key=lambda c: _distanza_quadrata(c.position, buco.centro))
        for coniglio in candidati:
            if coniglio.position not in buco.area:
                continue
            distanza = _distanza_quadrata(coniglio.position, buco.centro)
            for cella in sorted(_vicini(coniglio.position), key=lambda c: _distanza_quadrata(c, buco.centro)):
                if _distanza_quadrata(cella, buco.centro) >= distanza or not world.is_free(*cella, occupate):
                    continue
                world.sposta_coniglio(coniglio, cella, occupate)
                coniglio.movement_blocked_until = max(coniglio.movement_blocked_until, world.tick + 1)
                if coniglio.position == buco.centro:
                    colpisci_conigli(world, {buco.centro}, DeathCause.BLACK_HOLE)
                    occupate.remove(buco.centro)
                break


def chiudi_buchi_neri(world):
    restanti = []
    for buco in world.buchi_neri:
        colpisci_conigli(world, {buco.centro}, DeathCause.BLACK_HOLE)
        if world.tick < buco.fine:
            restanti.append(buco)
        else:
            _cambia_tile_evento(world, buco.centro, Terrain.BARREN)
            world.carote.discard(buco.centro)
    world.buchi_neri = restanti


def aggiorna_eventi(world):
    world.impatti_meteore.clear()
    world.scia_tornado.clear()
    world.tratti_tornado.clear()
    for cella, fine in list(world.ghiaccio_fine.items()):
        if world.tick >= fine:
            _cambia_tile_evento(world, cella, Terrain.WATER)
    world.fuoco_fine = {cella: fine for cella, fine in world.fuoco_fine.items() if world.tick < fine}
    colpisci_conigli(world, world.fuoco_fine, DeathCause.FIRE)
    for vortice in world.tornado_attivi:
        _passo_tornado(world, vortice)
    world.tornado_attivi = [vortice for vortice in world.tornado_attivi if vortice.tick_rimasti]
    future = []
    for ondata in world.ondate_epidemia:
        while world.tick >= ondata.tick:
            _ondata_epidemia(world, ondata)
            if ondata.rimanenti == 1:
                break
            ondata = replace(ondata, tick=ondata.tick + TICKS_PER_DAY, rimanenti=ondata.rimanenti - 1)
        else:
            future.append(ondata)
    world.ondate_epidemia = future
    _avanza_lava(world)
    _attrazione_buchi_neri(world)


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe, "crea_acqua": crea_acqua, "letargo": letargo,
          "concime": concime, "scava_tane": scava_tane, "portale": portale}


def esegui(world: World, chiamata, strumenti=STRUMENTI):
    """Valida e applica una chiamata con gli strumenti di chi la fa (chat o
    aiutante). Se non è valida, il mondo non cambia."""
    try:
        chiamata = normalizza(chiamata)
    except ValueError as errore:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": str(errore)}
    motivo = valida(chiamata, strumenti)
    nome = chiamata["tool"]
    if motivo is None and nome == "portale" and chiamata["args"]["da"] == chiamata["args"]["a"]:
        motivo = "Il portale collega due regioni diverse."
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
    """Il meteo locale e la stagione globale moltiplicano il ritmo di ricrescita."""
    return GRASS_WEATHER_MULTIPLIER[world.meteo[regione]] * world.season_factor


def _peso_cella(world, cella, peso_regione):
    if cella in world.ombra:
        return 0
    if cella in world.siccita_fine:
        return min(peso_regione, GRASS_WEATHER_MULTIPLIER["siccita"] * world.season_factor)
    return peso_regione


def totale_di_ricrescita(world):
    """La base giornaliera moltiplicata per la media dei pesi delle regioni."""
    celle = celle_per_regione(world.width)
    pesi = {r: _peso_regione(world, r) for r in REGIONI}
    totale = sum(len(celle[r]) * pesi[r] for r in REGIONI)
    for cella in world.siccita_fine.keys() | world.ombra:
        peso = pesi[regione_di(*cella, world.width)]
        totale += _peso_cella(world, cella, peso) - peso
    media = totale / (world.width * world.height)
    return round(GRASS_REGROWTH * media)


def ricrescita_del_giorno(world):
    """All'alba alcune celle di terra tornano erba. Restituisce quante.

    La stagione globale e il meteo di ogni regione determinano il totale. Pioggia e prato umido aumentano
    il peso delle celle idonee nell'estrazione.
    """
    terra = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS and (x, y) not in world.ombra]
    pesi = {r: _peso_regione(world, r) for r in REGIONI}
    prato_umido = prato_umido_attivo(world)
    if all(peso == 1 for peso in pesi.values()) and not prato_umido and not world.siccita_fine and not world.ombra:
        scelte = world.rng.sample(terra, min(GRASS_REGROWTH, len(terra)))
    else:
        n = totale_di_ricrescita(world)
        pesate = [
            (cella, _peso_cella(world, cella, pesi[regione_di(*cella, world.width)])
             * (PESO_PRATO_UMIDO if cella in prato_umido else 1))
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


RAGGIO_RIVA = in_scala_su(3)        # celle di distanza dall'acqua (anche in diagonale)
PROBABILITA_RIVA = 0.25  # probabilità di ricrescita all'alba con meteo normale e fattore di stagione 1


def celle_di_riva(world):
    """Le celle di erba bassa entro RAGGIO_RIVA celle da un'acqua qualsiasi."""
    return sorted((x, y) for x, y in _celle_vicine_all_acqua(world)
                  if world.tiles[y][x] is Terrain.SHORT_GRASS)


def _celle_vicine_all_acqua(world, raggio=RAGGIO_RIVA):
    lato, r = world.width, raggio
    riva = set()
    for y, riga in enumerate(world.tiles):
        for x, tile in enumerate(riga):
            if tile is not Terrain.WATER:
                continue
            for ny in range(max(0, y - r), min(lato, y + r + 1)):
                for nx in range(max(0, x - r), min(lato, x + r + 1)):
                    riva.add((nx, ny))
    return riva


def prato_umido_attivo(world):
    """Il prato del laghetto iniziale conserva il bonus vicino ad acqua libera."""
    if not world.acqua_iniziale_alterata:
        return world.wet_tiles
    return world.wet_tiles & _celle_vicine_all_acqua(world, raggio=in_scala(5))


RAGGIO_CERCHIO_ERBA = in_scala(3)  # 29 celle per cerchio sulla mappa da 128


def _celle_cerchio(r):
    return sum(dx * dx + dy * dy <= r * r for dx in range(-r, r + 1) for dy in range(-r, r + 1))


# cerchi d'erba al giorno su tutta la mappa, nella sfida: 5 sulla mappa da 128;
# su un'altra mappa tanti quanti danno la stessa quota di celle d'erba
CERCHI_ERBA = in_scala_area(5) * _celle_cerchio(3) / _celle_cerchio(RAGGIO_CERCHIO_ERBA)


def ricrescita_sparsa(world):
    """Solo nella sfida: all'alba nascono in media CERCHI_ERBA cerchi d'erba di
    raggio 3 in punti a caso della mappa. Ogni regione ne riceve in proporzione
    alla sua area e al fattore della stagione globale. Nel cerchio solo l'erba bassa
    torna alta. Sono macchie d'erba lontane dall'acqua che danno ai
    conigli un motivo per spostarsi. Restituisce quante celle sono ricresciute."""
    r = RAGGIO_CERCHIO_ERBA
    cerchio = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    n = 0
    for regione, celle in celle_per_regione(world.width).items():
        attesi = CERCHI_ERBA * len(celle) / world.width ** 2 * world.season_factor
        if world.meteo[regione] == "inverno":
            attesi = 0
        quanti = int(attesi) + (world.rng.random() < attesi - int(attesi))
        for _ in range(quanti):
            cx, cy = world.rng.choice(celle)
            for dx, dy in cerchio:
                x, y = cx + dx, cy + dy
                if (world.in_bounds(x, y) and world.tiles[y][x] is Terrain.SHORT_GRASS
                        and (x, y) not in world.ombra and _peso_regione(world, regione_di(x, y, world.width)) > 0):
                    if (x, y) in world.siccita_fine and world.rng.random() >= GRASS_WEATHER_MULTIPLIER["siccita"]:
                        continue
                    world.tiles[y][x] = Terrain.TALL_GRASS
                    n += 1
    if n:
        world.terrain_version += 1
    return n


PROBABILITA_CAROTA = in_scala_area(0.3)   # nella sfida: all'alba nasce una carota con probabilità 30% (circa una ogni 3 giorni)



def nascono_carote(world):
    """All'alba, con probabilità PROBABILITA_CAROTA, nasce una carota su una cella
    d'erba a caso (non acqua, non terra sterile, non dove ce n'è già una).
    Resta finché qualcuno la mangia."""
    if world.rng.random() < PROBABILITA_CAROTA:
        for _ in range(20):   # qualche tentativo per trovare una cella d'erba
            x, y = world.rng.randrange(world.width), world.rng.randrange(world.height)
            if world.tiles[y][x] in (Terrain.TALL_GRASS, Terrain.SHORT_GRASS) and (x, y) not in world.carote:
                world.carote.add((x, y))
                world.terrain_version += 1
                break


def mangia_carota(world, rabbit):
    """Il coniglio mangia la carota della sua cella: quel giorno non consuma cibo."""
    world.carote.discard(rabbit.position)
    world.terrain_version += 1
    rabbit.carrot_until = (world.tick // TICKS_PER_DAY + 1) * TICKS_PER_DAY   # fino alla fine del giorno


def ricrescita_riva(world):
    """Vicino all'acqua l'erba ricresce in fretta: all'alba ogni cella di erba
    bassa della riva torna alta con probabilità PROBABILITA_RIVA, moltiplicata
    per il fattore di stagione e per il meteo della sua regione (pioggia × 2,
    siccità × 0,3, inverno × 0). Si aggiunge alla ricrescita normale.
    Restituisce quante celle sono ricresciute."""
    n = 0
    for x, y in celle_di_riva(world):
        peso = _peso_regione(world, regione_di(x, y, world.width))
        p = PROBABILITA_RIVA * _peso_cella(world, (x, y), peso)
        if world.rng.random() < p:
            world.tiles[y][x] = Terrain.TALL_GRASS
            n += 1
    if n:
        world.terrain_version += 1
    return n


def consumo_fame(world, rabbit):
    """I punti di cibo che il coniglio consuma alla fine del giorno."""
    regione = regione_di(rabbit.x, rabbit.y, world.width)
    if rabbit.position in getattr(world, "tane", ()):
        return 0   # nella tana non si consuma cibo
    if world.tick <= rabbit.carrot_until:
        return 0   # una carota salta il consumo del giorno
    meteo = world.meteo[regione]
    consumo = {"inverno": WINTER_HUNGER_PER_DAY, "caldo": 2 * HUNGER_PER_DAY}.get(meteo, HUNGER_PER_DAY)
    if in_letargo(world, rabbit):
        consumo = round(consumo * FAME_IN_LETARGO)
    return consumo
