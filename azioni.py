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
from collections import deque
from functools import lru_cache

from strumenti import STRUMENTI, STRUMENTI_PARTITA, normalizza, parametri_evento, valida
from world import (
    GRASS_REGROWTH, GRASS_WEATHER_MULTIPLIER, HUNGER_PER_TICK, TICKS_PER_DAY, WEATHER_DAYS,
    WINTER_HUNGER_PER_TICK, DeathCause, ImpattoMeteora, MeteoraInVolo, Terrain, Tornado, TrattoTornado, World,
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
    """Un fiume o un lago nella regione, con le montagne escluse.
    I conigli sulle celle che diventano acqua annegano."""
    celle = _celle_fiume(world, regione) if forma == "fiume" else _celle_lago(world, regione)
    annegati_prima = world.deaths[DeathCause.DROWNING]
    nuove = sum(world.set_water(x, y) for x, y in celle)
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
        p = PROBABILITA_CONCIME * _peso_regione(world, r)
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
        if all(world.tiles[y][x] not in (Terrain.WATER, Terrain.MOUNTAIN)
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


def _bersagli(world, regione, bersaglio):
    celle = celle_di(regione, world.width)
    x = round(sum(x for x, _ in celle) / len(celle))
    y = round(sum(y for _, y in celle) / len(celle))
    if bersaglio.startswith("bordo_"):
        dx, dy = VERSI[bersaglio.removeprefix("bordo_")]
        if dx:
            x = (min if dx < 0 else max)(cx for cx, _ in celle)
        if dy:
            y = (min if dy < 0 else max)(cy for _, cy in celle)
    elif bersaglio == "vicino_ai_conigli":
        conigli = [c.position for c in world.rabbits if regione_di(*c.position, world.width) == regione]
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


def _passo_tornado(world, vortice):
    """Applica tutte le sezioni attraversate nel tick, senza saltare celle."""
    morti = 0
    dx, dy = vortice.direzione
    inizio = -(vortice.larghezza // 2)
    # Le fasce di larghezza pari sono centrate a metà tra due celle.
    decentramento = 0.5 if vortice.larghezza % 2 == 0 else 0
    centro_x, centro_y = 0.5 + dy * decentramento, 0.5 - dx * decentramento
    partenza = (vortice.x + centro_x, vortice.y + centro_y)
    arrivo = None
    for _ in range(VELOCITA_TORNADO):
        if not world.in_bounds(vortice.x, vortice.y):
            vortice.tick_rimasti = 0
            break
        fascia = {(vortice.x - dy * d, vortice.y + dx * d)
                  for d in range(inizio, inizio + vortice.larghezza)}
        fascia = {cella for cella in fascia if world.in_bounds(*cella)}
        if vortice.ferma_al_lago and any(world.tiles[y][x] in ACQUA_E_GHIACCIO for x, y in fascia):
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


def tornado(world, regione, direzione, partenza, larghezza, durata_tick, ferma_al_lago, cella=None):
    x, y = cella if cella is not None else _bersagli(world, regione, partenza)[0]
    vortice = Tornado(x, y, VERSI[direzione], larghezza, durata_tick, ferma_al_lago)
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


def _cerchio(centro, raggio):
    x, y = centro
    return {(x + dx, y + dy) for dy in range(-raggio, raggio + 1)
            for dx in range(-raggio, raggio + 1) if dx * dx + dy * dy <= raggio * raggio}


def _accendi(world, celle, durata_tick):
    fine = world.tick + durata_tick
    for x, y in celle:
        tile = world.tiles[y][x]
        if tile is Terrain.ICE:
            _cambia_tile_evento(world, (x, y), Terrain.WATER)
        elif tile not in (Terrain.WATER, Terrain.MOUNTAIN):
            _cambia_tile_evento(world, (x, y), Terrain.BARREN)
            world.fuoco_fine[x, y] = max(fine, world.fuoco_fine.get((x, y), 0))


def fuoco(world, regione, bersaglio, forma, direzione, raggio, durata_tick, risparmia_riva, cella=None):
    protette = _celle_vicine_all_acqua(world) if risparmia_riva else set()
    ostacoli = (Terrain.WATER, Terrain.MOUNTAIN)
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
        area = {(centro[0] + dx * i, centro[1] + dy * i) for i in range(raggio + 1)}
    else:
        area = _cerchio(centro, raggio)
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
    _accendi(world, colpite, durata_tick)
    morti = colpisci_conigli(world, fiamme, DeathCause.FIRE)
    riva = ", riva risparmiata" if risparmia_riva else ""
    dettaglio = f" verso {direzione}" if forma == "striscia" else ""
    return f"Fuoco a {regione}, {forma}{dettaglio}, raggio {raggio}, {durata_tick} tick{riva}. Morti: {morti}."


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


def meteore(world, regione, bersaglio, numero, raggio, distanza_minima, durata_tick, evita_acqua,
            diametro=None, cella=None):
    if diametro is None:
        diametro = 2 * raggio + 1
    if cella is not None:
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
        bersagli = _bersagli(world, regione, bersaglio)
    elif numero == 1:
        bersagli = [cella]
    else:
        vicine = sorted(celle_di(regione, world.width), key=lambda punto: _distanza_quadrata(cella, punto))
        bersagli = [cella, *vicine]
    offset = _offset_impatto_meteora(diametro)
    centri, pianificate = [], []
    for x, y in bersagli:
        if diametro > _diametro_massimo_meteora(world, x, y):
            continue
        if world.tiles[y][x] is Terrain.MOUNTAIN:
            continue
        if any(_distanza_quadrata((x, y), altro) < distanza_minima ** 2 for altro in centri):
            continue
        if evita_acqua and any(world.tiles[y + dy][x + dx] in ACQUA_E_GHIACCIO for dx, dy in offset):
            if (x, y) == cella:
                raise ValueError(f"L'impatto centrato in ({x}, {y}) tocca acqua o ghiaccio.")
            continue
        area = {(x + dx, y + dy) for dx, dy in offset}
        centri.append((x, y))
        pianificate.append(MeteoraInVolo(ImpattoMeteora(x, y, diametro), area, durata_tick, evita_acqua))
        if len(centri) == numero:
            break
    if len(centri) != numero:
        raise ValueError(f"Non trovo spazio per {numero} impatti: riduci il diametro o la distanza minima.")
    world.meteore_in_volo.extend(pianificate)
    return (f"Meteore in arrivo a {regione}: {numero}, diametro {diametro} tile, "
            f"distanza minima {distanza_minima}, fuoco {durata_tick} tick.")


def aggiorna_meteore(world, elapsed_ms):
    """Fa avanzare le meteore e applica i danni nel momento dell'impatto."""
    if not world.meteore_in_volo:
        return None
    ancora_in_volo = []
    morti = None
    for meteora in world.meteore_in_volo:
        meteora.millisecondi_rimasti -= elapsed_ms
        if meteora.millisecondi_rimasti > 0:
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
        _accendi(world, area, meteora.durata_fuoco)
    world.meteore_in_volo = ancora_in_volo
    return morti


GRAVITA_EPIDEMIA = {"lieve": 0.2, "media": 0.5, "grave": 0.75}


def _ondata_epidemia(world, regione, gravita, risparmia_letargo):
    colpite = {c.position for c in world.rabbits
               if regione_di(*c.position, world.width) == regione
               and not (risparmia_letargo and in_letargo(world, c))
               and world.rng.random() < GRAVITA_EPIDEMIA[gravita]}
    morti = colpisci_conigli(world, colpite, DeathCause.EPIDEMIC)
    world.ultima_ondata = (world.tick, regione, morti)
    return morti


def epidemia(world, regione, gravita, ondate, risparmia_letargo):
    world.ondate_epidemia.extend((world.tick + i * TICKS_PER_DAY, regione, gravita, risparmia_letargo)
                                 for i in range(1, ondate))
    morti = _ondata_epidemia(world, regione, gravita, risparmia_letargo)
    letargo = ", letargo risparmiato" if risparmia_letargo else ""
    return f"Epidemia {gravita} a {regione}, ondate: {ondate}{letargo}. Morti alla prima: {morti}."


def ghiaccio(world, regione, bersaglio, porzione, durata_giorni, massimo_celle, cella=None):
    if cella is None:
        bersagli = _bersagli(world, regione, bersaglio)
        centro = next(((x, y) for x, y in bersagli if world.tiles[y][x] in ACQUA_E_GHIACCIO), None)
        if centro is None:
            raise ValueError(f"Non c'è acqua a {regione} da congelare.")
    else:
        x, y = centro = cella
        if world.tiles[y][x] not in ACQUA_E_GHIACCIO:
            raise ValueError(f"La cella ({x}, {y}) non appartiene a uno specchio d'acqua.")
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
    area = sorted(bacino, key=lambda cella: (_distanza_quadrata(centro, cella), cella))[:massimo_celle]
    fine = world.tick + durata_giorni * TICKS_PER_DAY
    for cella in area:
        _cambia_tile_evento(world, cella, Terrain.ICE)
        world.ghiaccio_fine[cella] = max(fine, world.ghiaccio_fine.get(cella, 0))
    return f"Ghiaccio a {regione}, porzione {porzione}: {len(area)} celle per {durata_giorni} giorni."


EVENTI_DIVINI = {"tornado": tornado, "fuoco": fuoco, "meteore": meteore,
                 "epidemia": epidemia, "ghiaccio": ghiaccio}


def esegui_comando_divino(world, chiamata):
    nome = chiamata["tool"]
    if nome not in EVENTI_DIVINI:
        return esegui(world, chiamata, STRUMENTI_PARTITA)
    try:
        if world.finished:
            raise ValueError("La colonia è estinta. Premi F5 per ricominciare.")
        parametri = parametri_evento(nome, chiamata["args"])
        x, y = parametri.pop("x"), parametri.pop("y")
        if x is not None:
            if not world.in_bounds(x, y):
                raise ValueError(f"La cella ({x}, {y}) è fuori dalla mappa.")
            parametri["regione"] = regione_di(x, y, world.width)
            if nome != "epidemia":
                parametri["cella"] = (x, y)
        rimasti = world.cooldown_eventi_fine.get(nome, world.tick) - world.tick
        if rimasti > 0:
            raise ValueError(f"{nome.capitalize()} in ricarica. Tick rimanenti: {rimasti}.")
        messaggio = EVENTI_DIVINI[nome](world, **parametri)
    except ValueError as errore:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": str(errore)}
    world.cooldown_eventi_fine[nome] = world.tick + COOLDOWN_EVENTI_TICK
    if x is not None:
        messaggio += f" Coordinate ({x}, {y})."
    return {"eseguita": True, "chiamata": chiamata, "messaggio": messaggio}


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
    for tick, regione, gravita, risparmia_letargo in world.ondate_epidemia:
        if world.tick >= tick:
            _ondata_epidemia(world, regione, gravita, risparmia_letargo)
        else:
            future.append((tick, regione, gravita, risparmia_letargo))
    world.ondate_epidemia = future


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
    """Il meteo locale e la stagione globale moltiplicano il ritmo di ricrescita."""
    return GRASS_WEATHER_MULTIPLIER[world.meteo[regione]] * world.season_factor


def totale_di_ricrescita(world):
    """La base giornaliera moltiplicata per la media dei pesi delle regioni."""
    celle = celle_per_regione(world.width)
    media = sum(len(celle[r]) * _peso_regione(world, r) for r in REGIONI) / (world.width ** 2)
    return round(GRASS_REGROWTH * media)


def ricrescita_del_giorno(world):
    """All'alba alcune celle di terra tornano erba. Restituisce quante.

    La stagione globale e il meteo di ogni regione determinano il totale. Pioggia e prato umido aumentano
    il peso delle celle idonee nell'estrazione.
    """
    terra = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS]
    pesi = {r: _peso_regione(world, r) for r in REGIONI}
    prato_umido = prato_umido_attivo(world)
    if all(peso == 1 for peso in pesi.values()) and not prato_umido:
        scelte = world.rng.sample(terra, min(GRASS_REGROWTH, len(terra)))
    else:
        n = totale_di_ricrescita(world)
        pesate = [
            (cella, pesi[regione_di(*cella, world.width)]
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


RAGGIO_RIVA = 3        # celle di distanza dall'acqua (anche in diagonale)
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
    return world.wet_tiles & _celle_vicine_all_acqua(world, raggio=5)


CERCHI_ERBA = 5          # cerchi d'erba al giorno su tutta la mappa, nella sfida
RAGGIO_CERCHIO_ERBA = 3  # 29 celle per cerchio


def ricrescita_sparsa(world):
    """Solo nella sfida: all'alba nascono in media CERCHI_ERBA cerchi d'erba di
    raggio 3 in punti a caso della mappa. Ogni regione ne riceve in proporzione
    alla sua area e al fattore della stagione globale. Nel cerchio solo l'erba bassa
    torna alta. Sono macchie d'erba lontane dall'acqua che danno ai
    conigli un motivo per spostarsi. Restituisce quante celle sono ricresciute."""
    r = RAGGIO_CERCHIO_ERBA
    cerchio = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    n = 0
    for celle in celle_per_regione(world.width).values():
        attesi = CERCHI_ERBA * len(celle) / world.width ** 2 * world.season_factor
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
