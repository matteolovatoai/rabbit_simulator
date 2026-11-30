"""La baseline: un interprete dei comandi a regole, senza LLM.

Cerca nel comando delle parole chiave e sceglie UNO strumento:

    1. catastrofe       "epidemia", "malattia"...  oppure  "incendio", "fuoco"...
    2. cambia_meteo     "pioggia", "siccità", "inverno"...
    3. crea_acqua       "lago", "stagno"...  oppure  "fiume", "torrente", "acqua"...
    4. ripristina_erba  "erba", "cibo", "mangiare"...

L'ordine conta: "brucia l'erba" contiene sia "bruc" sia "erba", e vince la
catastrofe perché viene prima; "fai piovere sul lago" resta pioggia. Per
l'acqua la forma è lago se c'è "lago" o "stagno", altrimenti fiume. La regione
si cerca in un elenco di parole; se non c'è, la chiamata esce senza regione e
il validatore la rifiuta. Se nessuna regola scatta, nessuna azione (= rifiuto).

Le liste di parole vengono dalla baseline del giorno 11, scritta prima di
qualunque eval set. Le radici dell'acqua sono state aggiunte con lo strumento
crea_acqua, prima di scrivere i casi d'acqua dell'eval set. Non vanno
ritoccate guardando gli errori sull'eval set, altrimenti il confronto con
l'LLM non vale più.

    python baseline.py "fai piovere a nord"
"""
import re
import sys

# parola chiave (inizio della parola) -> valore dell'argomento
EPIDEMIA = ("epidem", "malatt", "pest", "virus")
INCENDIO = ("incend", "fuoc", "bruc")
PIOGGIA = ("piogg", "piov")
SICCITA = ("siccit",)
INVERNO = ("invern", "nev", "gel")
NORMALE = ("normal",)
LAGO = ("lag", "stagn")
FIUME = ("fium", "torrent", "rusc", "acqua")
ERBA = ("erba", "cibo", "carot", "mangi", "fieno", "ripristin")

# parola -> regione. Le parole corte vanno confrontate intere:
# "est" è dentro "questo" e "foresta".
REGIONI_ESATTE = {"nord": "nord", "sud": "sud", "est": "est", "ovest": "ovest",
                  "ovunque": "tutto", "tutto": "tutto", "tutta": "tutto", "mondo": "tutto"}
REGIONI_INIZIO = {"settentrion": "nord", "meridion": "sud", "orient": "est",
                  "occident": "ovest", "centr": "centro"}


def parole(testo):
    """Il comando in minuscolo, spezzato in parole."""
    return re.findall(r"[a-zàèéìòù]+", testo.lower())


def contiene(ps, radici):
    """True se almeno una parola comincia con una delle radici."""
    return any(p.startswith(r) for p in ps for r in radici)


def trova_regione(ps):
    """La prima regione nominata nel comando, oppure None."""
    for p in ps:
        if p in REGIONI_ESATTE:
            return REGIONI_ESATTE[p]
        for radice, regione in REGIONI_INIZIO.items():
            if p.startswith(radice):
                return regione
    return None   # normalizza() toglie l'argomento vuoto e il validatore rifiuta


def interpreta(comando):
    """Dal comando alla lista di chiamate: [{"tool": ..., "args": {...}}], al massimo una."""
    ps = parole(comando)
    regione = trova_regione(ps)

    if contiene(ps, EPIDEMIA):
        return [{"tool": "catastrofe", "args": {"tipo": "epidemia", "regione": regione}}]
    if contiene(ps, INCENDIO):
        return [{"tool": "catastrofe", "args": {"tipo": "incendio", "regione": regione}}]

    for radici, evento in ((PIOGGIA, "pioggia"), (SICCITA, "siccita"),
                           (INVERNO, "inverno"), (NORMALE, "normale")):
        if contiene(ps, radici):
            return [{"tool": "cambia_meteo", "args": {"evento": evento, "regione": regione}}]

    if contiene(ps, LAGO):
        return [{"tool": "crea_acqua", "args": {"forma": "lago", "regione": regione}}]
    if contiene(ps, FIUME):
        return [{"tool": "crea_acqua", "args": {"forma": "fiume", "regione": regione}}]

    if contiene(ps, ERBA):
        return [{"tool": "ripristina_erba", "args": {"regione": regione}}]

    return []


if __name__ == "__main__":
    print(interpreta(" ".join(sys.argv[1:])))
