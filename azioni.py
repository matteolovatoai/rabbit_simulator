"""Gli effetti degli strumenti sul mondo (PROGETTO.md, sezioni 13.1-13.3).

Il motore chiama `esegui(mondo, chiamata)` con una chiamata prodotta da un
interprete (baseline o LLM). La chiamata passa dallo stesso validatore della
valutazione (strumenti.py) e solo dopo cambia il mondo.

Gli strumenti operano direttamente sulla partita in corso.
"""
from strumenti import normalizza, valida
from world import REGIONS, DeathCause, Terrain, World, celle_per_regione, regione_di

PROBABILITA_EPIDEMIA = 0.5


def celle_di(regione, lato):
    celle = celle_per_regione(lato)
    if regione == "tutto":
        return [cella for gruppo in celle.values() for cella in gruppo]
    return celle[regione]


def sostituisci_erba(mondo: World, regione: str, prima: Terrain, dopo: Terrain) -> int:
    n = 0
    for riga, colonna in celle_di(regione, mondo.width):
        if mondo.tiles[riga][colonna] is prima:
            mondo.tiles[riga][colonna] = dopo
            n += 1
    if n:
        mondo.terrain_version += 1
    return n


def ripristina_erba(mondo: World, regione: str):
    n = sostituisci_erba(mondo, regione, Terrain.SHORT_GRASS, Terrain.TALL_GRASS)
    return {"messaggio": f"{n} celle tornano erba ({regione})"}


def cambia_meteo(mondo: World, evento: str, regione: str):
    """Il meteo resta finché il giocatore non lo cambia di nuovo."""
    regioni = REGIONS if regione == "tutto" else (regione,)
    for nome in regioni:
        mondo.meteo[nome] = evento
    return {"messaggio": f"meteo {evento} ({regione})"}


def catastrofe(mondo: World, tipo: str, regione: str):
    """Epidemia: ogni coniglio della regione muore con probabilità 50%.
    Incendio: l'erba della regione diventa terra; i conigli non muoiono subito.
    """
    if tipo == "epidemia":
        morti = [c for c in mondo.rabbits
                 if (regione == "tutto" or regione_di(c.y, c.x, mondo.width) == regione)
                 and mondo.rng.random() < PROBABILITA_EPIDEMIA]
        id_morti = {c.id for c in morti}
        mondo.rabbits[:] = [c for c in mondo.rabbits if c.id not in id_morti]
        for coniglio in morti:
            mondo.record_death(coniglio, DeathCause.EPIDEMIC)
        return {"messaggio": f"epidemia ({regione}): {len(morti)} conigli morti", "morti": morti}

    n = sostituisci_erba(mondo, regione, Terrain.TALL_GRASS, Terrain.SHORT_GRASS)
    return {"messaggio": f"incendio ({regione}): {n} celle d'erba bruciate", "morti": []}


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe}


def esegui(mondo: World, chiamata):
    """Valida e applica una chiamata. Se non è valida, il mondo non cambia."""
    chiamata = normalizza(chiamata)
    motivo = valida(chiamata)
    if motivo:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": motivo}
    esito = AZIONI[chiamata["tool"]](mondo, **chiamata["args"])
    return {"eseguita": True, "chiamata": chiamata, **esito}
