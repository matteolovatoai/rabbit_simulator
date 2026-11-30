"""Gli effetti degli strumenti sul mondo (PROGETTO.md, sezioni 13.1-13.3).

Il gioco chiama `esegui(world, chiamata)` con una chiamata prodotta da un
interprete (baseline o LLM). La chiamata passa dallo stesso validatore della
valutazione (strumenti.py) e solo dopo cambia il `World` di world.py.

Corrispondenze con world.py:

- erba = Terrain.TALL_GRASS (si può mangiare)
- terra = Terrain.SHORT_GRASS (erba già mangiata, che può ricrescere)
- acqua = Terrain.WATER
- world.tiles[y][x]: y = riga (0 = bordo nord), x = colonna (0 = bordo ovest)

Il meteo vive in `world.meteo` (regione -> evento). `World` non lo crea: lo
crea `meteo_di(world)` la prima volta che serve, tutto "normale".

Due funzioni servono al game loop, non agli strumenti:

- ricrescita_del_giorno(world)  sostituisce World.regrow_grass, con il meteo
- consumo_fame(world, rabbit)   i punti di fame del passo: 10, 15 d'inverno

Se world.py le usa, deve importarle dentro il metodo (import locale),
perché azioni.py importa già world.py.
"""
from functools import lru_cache

from strumenti import normalizza, valida
from world import GRASS_REGROWTH, DeathCause, Terrain

REGIONI = ["nord", "sud", "ovest", "est", "centro"]   # "tutto" le comprende tutte

RICRESCITA_GIORNALIERA = GRASS_REGROWTH
MOLTIPLICATORE_ERBA = {"normale": 1.0, "pioggia": 2.0, "siccita": 0.3, "inverno": 0.0}
CONSUMO_FAME = {"normale": 10, "pioggia": 10, "siccita": 10, "inverno": 15}
PROBABILITA_EPIDEMIA = 0.5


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
    if regione == "tutto":
        return [c for r in REGIONI for c in celle_per_regione(lato)[r]]
    return celle_per_regione(lato)[regione]


def meteo_di(world):
    """Il meteo per regione; lo crea, tutto normale, la prima volta."""
    if not hasattr(world, "meteo"):
        world.meteo = {r: "normale" for r in REGIONI}
    return world.meteo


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
    """Tutte le celle di terra della regione tornano erba. L'acqua non cambia."""
    n = _cambia_terreno(world, celle_di(regione, world.width), Terrain.SHORT_GRASS, Terrain.TALL_GRASS)
    return {"messaggio": f"{n} celle tornano erba ({regione})"}


def cambia_meteo(world, evento, regione):
    """Il meteo resta finché il giocatore non lo cambia di nuovo."""
    meteo = meteo_di(world)
    for r in REGIONI:
        if regione in ("tutto", r):
            meteo[r] = evento
    return {"messaggio": f"meteo {evento} ({regione})"}


def catastrofe(world, tipo, regione):
    """Epidemia: ogni coniglio della regione muore con probabilità 50%; le
    morti si registrano come le altre (World.record_death).
    Incendio: l'erba della regione diventa terra; i conigli non muoiono subito.
    """
    if tipo == "epidemia":
        sopravvissuti, morti = [], 0
        for rabbit in world.rabbits:
            colpito = regione == "tutto" or regione_di(rabbit.x, rabbit.y, world.width) == regione
            if colpito and world.rng.random() < PROBABILITA_EPIDEMIA:
                world.record_death(rabbit, DeathCause.EPIDEMIC)
                morti += 1
            else:
                sopravvissuti.append(rabbit)
        world.rabbits = sopravvissuti
        return {"messaggio": f"epidemia ({regione}): {morti} conigli morti"}

    n = _cambia_terreno(world, celle_di(regione, world.width), Terrain.TALL_GRASS, Terrain.SHORT_GRASS)
    return {"messaggio": f"incendio ({regione}): {n} celle d'erba bruciate"}


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe}


def esegui(world, chiamata):
    """Valida e applica una chiamata. Se non è valida, il mondo non cambia."""
    chiamata = normalizza(chiamata)
    motivo = valida(chiamata)
    if motivo:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": motivo}
    esito = AZIONI[chiamata["tool"]](world, **chiamata["args"])
    return {"eseguita": True, "chiamata": chiamata, **esito}


# ---------------------------------------------------------------- per il game loop
def totale_di_ricrescita(meteo, lato):
    """Quante celle ricrescono oggi su tutta la mappa: 15 × la media dei
    moltiplicatori del meteo, pesata per l'area delle regioni, arrotondata.
    Con tutto il meteo normale fa 15."""
    celle = celle_per_regione(lato)
    media = sum(len(celle[r]) * MOLTIPLICATORE_ERBA[meteo[r]] for r in REGIONI) / (lato * lato)
    return round(RICRESCITA_GIORNALIERA * media)


def ricrescita_del_giorno(world):
    """All'alba alcune celle di terra tornano erba. Restituisce quante.

    Con tutto il meteo normale la regola è identica a quella del motore
    (PROGETTO.md, sezione 3): fino a 15 celle di terra scelte a caso su
    tutta la mappa, con la stessa chiamata a world.rng.

    Con un meteo diverso cambiano il totale (totale_di_ricrescita) e la
    probabilità di ogni cella, che pesa quanto il moltiplicatore della sua
    regione: più erba dove piove, nessuna dove è inverno.
    """
    meteo = meteo_di(world)
    terra = [(x, y) for y, riga in enumerate(world.tiles) for x, tile in enumerate(riga)
             if tile is Terrain.SHORT_GRASS]
    if all(evento == "normale" for evento in meteo.values()):
        scelte = world.rng.sample(terra, min(RICRESCITA_GIORNALIERA, len(terra)))
    else:
        n = totale_di_ricrescita(meteo, world.width)
        pesate = [(cella, MOLTIPLICATORE_ERBA[meteo[regione_di(*cella, world.width)]]) for cella in terra]
        pesate = [(cella, peso) for cella, peso in pesate if peso > 0]
        # estrazione pesata senza ripetizioni: chiave casuale u^(1/peso), si tengono le più alte
        chiavi = [(world.rng.random() ** (1 / peso), cella) for cella, peso in pesate]
        scelte = [cella for _, cella in sorted(chiavi, reverse=True)[:n]]
    for x, y in scelte:
        world.tiles[y][x] = Terrain.TALL_GRASS
    if terra:
        world.terrain_version += 1   # come World.regrow_grass
    return len(scelte)


def consumo_fame(world, rabbit):
    """I punti di fame che il coniglio perde in questo passo."""
    return CONSUMO_FAME[meteo_di(world)[regione_di(rabbit.x, rabbit.y, world.width)]]
