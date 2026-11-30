"""Gli effetti degli strumenti sul mondo (PROGETTO.md, sezioni 13.1-13.3).

Il motore chiama `esegui(mondo, chiamata)` con una chiamata prodotta da un
interprete (baseline o LLM). La chiamata passa dallo stesso validatore della
valutazione (strumenti.py) e solo dopo cambia il mondo.

Interfaccia minima che il motore deve offrire nell'oggetto `mondo`:

- mondo.terreno  matrice lato × lato di "erba", "terra", "acqua":
                 mondo.terreno[riga][colonna], riga 0 = bordo nord,
                 colonna 0 = bordo ovest
- mondo.conigli  lista dei conigli vivi; ogni coniglio ha .riga e .colonna
- mondo.meteo    dizionario regione -> evento, all'inizio tutto "normale"
                 (crearlo con meteo_iniziale())
- mondo.rng      random.Random con il seed della partita

Due funzioni servono al game loop, non agli strumenti:

- ricrescita_del_giorno(mondo)  la ricrescita dell'erba con il meteo
- consumo_fame(mondo, coniglio) 10 punti, 15 d'inverno
"""
import math
from functools import lru_cache

from strumenti import normalizza, valida

REGIONI = ["nord", "sud", "ovest", "est", "centro"]   # "tutto" le comprende tutte

RICRESCITA_GIORNALIERA = 15
MOLTIPLICATORE_ERBA = {"normale": 1.0, "pioggia": 2.0, "siccita": 0.3, "inverno": 0.0}
CONSUMO_FAME = {"normale": 10, "pioggia": 10, "siccita": 10, "inverno": 15}
PROBABILITA_EPIDEMIA = 0.5


# ---------------------------------------------------------------- regioni
def regione_di(riga, colonna, lato):
    """La regione di una cella. Ogni cella sta in una sola regione.

    Centro: il quadrato del terzo centrale. Il resto della mappa si divide
    lungo le diagonali: una cella appartiene al bordo a cui è più vicina.
    A pari distanza vince il primo in quest'ordine: nord, sud, ovest, est.
    """
    terzo = lato // 3
    if terzo <= riga < lato - terzo and terzo <= colonna < lato - terzo:
        return "centro"
    distanze = [(riga, "nord"), (lato - 1 - riga, "sud"),
                (colonna, "ovest"), (lato - 1 - colonna, "est")]
    return min(distanze, key=lambda d: d[0])[1]


@lru_cache(maxsize=4)
def celle_per_regione(lato):
    """Regione -> lista delle celle (riga, colonna). Calcolata una volta per lato."""
    celle = {r: [] for r in REGIONI}
    for riga in range(lato):
        for colonna in range(lato):
            celle[regione_di(riga, colonna, lato)].append((riga, colonna))
    return celle


def celle_di(regione, lato):
    if regione == "tutto":
        return [c for r in REGIONI for c in celle_per_regione(lato)[r]]
    return celle_per_regione(lato)[regione]


def meteo_iniziale():
    return {r: "normale" for r in REGIONI}


# ---------------------------------------------------------------- i tre strumenti
def ripristina_erba(mondo, regione):
    """Tutte le celle di terra della regione tornano erba. L'acqua non cambia."""
    n = 0
    for riga, colonna in celle_di(regione, len(mondo.terreno)):
        if mondo.terreno[riga][colonna] == "terra":
            mondo.terreno[riga][colonna] = "erba"
            n += 1
    return {"messaggio": f"{n} celle tornano erba ({regione})"}


def cambia_meteo(mondo, evento, regione):
    """Il meteo resta finché il giocatore non lo cambia di nuovo."""
    for r in REGIONI:
        if regione in ("tutto", r):
            mondo.meteo[r] = evento
    return {"messaggio": f"meteo {evento} ({regione})"}


def catastrofe(mondo, tipo, regione):
    """Epidemia: ogni coniglio della regione muore con probabilità 50%.
    Incendio: l'erba della regione diventa terra; i conigli non muoiono subito.

    Restituisce anche i conigli morti, così il motore libera le loro celle e
    registra l'evento (PROGETTO.md, sezioni 9 e 11).
    """
    lato = len(mondo.terreno)
    if tipo == "epidemia":
        morti = [c for c in mondo.conigli
                 if (regione == "tutto" or regione_di(c.riga, c.colonna, lato) == regione)
                 and mondo.rng.random() < PROBABILITA_EPIDEMIA]
        id_morti = {id(c) for c in morti}
        mondo.conigli[:] = [c for c in mondo.conigli if id(c) not in id_morti]
        return {"messaggio": f"epidemia ({regione}): {len(morti)} conigli morti", "morti": morti}

    n = 0
    for riga, colonna in celle_di(regione, lato):
        if mondo.terreno[riga][colonna] == "erba":
            mondo.terreno[riga][colonna] = "terra"
            n += 1
    return {"messaggio": f"incendio ({regione}): {n} celle d'erba bruciate", "morti": []}


AZIONI = {"ripristina_erba": ripristina_erba, "cambia_meteo": cambia_meteo,
          "catastrofe": catastrofe}


def esegui(mondo, chiamata):
    """Valida e applica una chiamata. Se non è valida, il mondo non cambia."""
    chiamata = normalizza(chiamata)
    motivo = valida(chiamata)
    if motivo:
        return {"eseguita": False, "chiamata": chiamata, "messaggio": motivo}
    esito = AZIONI[chiamata["tool"]](mondo, **chiamata["args"])
    return {"eseguita": True, "chiamata": chiamata, **esito}


# ---------------------------------------------------------------- per il game loop
def quote_di_ricrescita(meteo, lato, rng=None):
    """Quante celle ricrescono in ogni regione oggi.

    A ogni regione spettano 15 × (sua parte di mappa) × moltiplicatore del
    meteo. Il totale si arrotonda all'intero più vicino e si divide con il
    metodo dei resti più grandi: con tutto il meteo normale il totale resta
    esattamente 15, come nella regola del motore (PROGETTO.md, sezione 3).
    A parità di resto (nord e sud, ovest ed est hanno la stessa area) decide
    il caso, altrimenti la stessa regione vincerebbe ogni giorno.
    """
    celle = celle_per_regione(lato)
    quote = {r: RICRESCITA_GIORNALIERA * len(celle[r]) / (lato * lato) * MOLTIPLICATORE_ERBA[meteo[r]]
             for r in REGIONI}
    intere = {r: math.floor(q) for r, q in quote.items()}
    da_dare = round(sum(quote.values())) - sum(intere.values())
    spareggio = {r: rng.random() if rng else 0.0 for r in REGIONI}
    ordine = sorted(REGIONI, key=lambda r: (quote[r] - intere[r], spareggio[r]), reverse=True)
    for r in ordine[:da_dare]:
        intere[r] += 1
    return intere


def ricrescita_del_giorno(mondo):
    """All'inizio di un nuovo giorno: celle di terra scelte a caso tornano erba,
    secondo le quote del meteo. Restituisce quante celle sono ricresciute."""
    lato = len(mondo.terreno)
    totale = 0
    for regione, n in quote_di_ricrescita(mondo.meteo, lato, mondo.rng).items():
        terra = [(r, c) for r, c in celle_per_regione(lato)[regione] if mondo.terreno[r][c] == "terra"]
        for riga, colonna in mondo.rng.sample(terra, min(n, len(terra))):
            mondo.terreno[riga][colonna] = "erba"
            totale += 1
    return totale


def consumo_fame(mondo, coniglio):
    """I punti di fame che il coniglio perde in questo passo."""
    regione = regione_di(coniglio.riga, coniglio.colonna, len(mondo.terreno))
    return CONSUMO_FAME[mondo.meteo[regione]]
