"""Il contratto degli strumenti e il validatore (PROGETTO.md, sezione 13).

Lo usano tutti gli interpreti, baseline e LLM: così il confronto misura solo
l'interprete, non la validazione.

Una chiamata è un dizionario: {"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": "nord"}}
"""

REGIONI = ["nord", "sud", "est", "ovest", "centro", "tutto"]

# per ogni strumento: argomento -> valori ammessi
STRUMENTI = {
    "ripristina_erba": {"regione": REGIONI},
    "cambia_meteo": {"evento": ["pioggia", "siccita", "inverno", "normale"], "regione": REGIONI},
    "catastrofe": {"tipo": ["epidemia", "incendio"], "regione": REGIONI},
}

STRUMENTI_PARTITA = {
    "ripristina_erba": {"regione": [r for r in REGIONI if r != "tutto"]},
    "cambia_meteo": {"evento": ["pioggia", "normale"], "regione": REGIONI},
}


def normalizza(chiamata):
    """Toglie gli argomenti vuoti. Non c'è nessun valore predefinito: una
    chiamata senza regione non passa il validatore (sezione 13.4)."""
    args = {k: v for k, v in chiamata.get("args", {}).items() if v not in (None, "")}
    return {"tool": chiamata.get("tool"), "args": args}


def valida(chiamata):
    """None se la chiamata si può eseguire, altrimenti il motivo del rifiuto."""
    nome, args = chiamata["tool"], chiamata["args"]
    if nome not in STRUMENTI:
        return f"lo strumento {nome!r} non esiste"
    ammessi = STRUMENTI[nome]
    for arg in ammessi:
        if arg not in args:
            return f"manca l'argomento {arg}"
    for arg, valore in args.items():
        if arg not in ammessi:
            return f"l'argomento {arg} non esiste per {nome}"
        if valore not in ammessi[arg]:
            return f"{valore!r} non è un valore ammesso per {arg}"
    return None
