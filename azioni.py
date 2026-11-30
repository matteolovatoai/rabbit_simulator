"""Gli effetti degli strumenti sul mondo (PROGETTO.md, sezioni 13.1-13.3).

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

from strumenti import STRUMENTI_PARTITA, normalizza, valida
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


# ---------------------------------------------------------------- i tre strumenti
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


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe}


def esegui(world: World, chiamata):
    """Valida e applica una chiamata. Se non è valida, il mondo non cambia."""
    chiamata = normalizza(chiamata)
    motivo = valida(chiamata)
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
    return len(scelte)


def consumo_fame(world, rabbit):
    """I punti di cibo che il coniglio consuma in questo passo."""
    regione = regione_di(rabbit.x, rabbit.y, world.width)
    return WINTER_HUNGER_PER_TICK if world.meteo[regione] == "inverno" else HUNGER_PER_TICK
