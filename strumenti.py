"""Il contratto degli strumenti e il validatore (PROGETTO.md, sezione 13).

Lo usano tutti gli interpreti, baseline e LLM: così il confronto misura solo
l'interprete, non la validazione.

Una chiamata è un dizionario: {"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": "nord"}}
"""

from world import MAP_SIZE

REGIONI = ["nord", "sud", "est", "ovest", "centro", "tutto"]

# per ogni strumento: argomento -> valori ammessi
STRUMENTI = {
    "ripristina_erba": {"regione": REGIONI},
    "cambia_meteo": {"evento": ["pioggia", "siccita", "inverno", "normale"], "regione": REGIONI},
    "catastrofe": {"tipo": ["epidemia", "incendio"], "regione": REGIONI},
    "crea_acqua": {"forma": ["fiume", "lago"], "regione": REGIONI},
}

# L'aiutante (aiutante.py) fa crescere i conigli: un'azione ogni 5 giorni, in
# una regione sola. Non crea erba: crea acqua, e vicino all'acqua l'erba
# ricresce in fretta (azioni.ricrescita_riva); oppure cambia il meteo, o
# manda i conigli in letargo per passare l'inverno (azioni.letargo).
REGIONI_AIUTANTE = [r for r in REGIONI if r != "tutto"]
STRUMENTI_AIUTANTE = {
    "crea_acqua": {"forma": ["fiume", "lago"], "regione": REGIONI_AIUTANTE},
    "cambia_meteo": {"evento": ["pioggia", "normale"], "regione": REGIONI_AIUTANTE},
    "letargo": {"regione": REGIONI_AIUTANTE},
    "concime": {"regione": REGIONI_AIUTANTE},
    "scava_tane": {"regione": REGIONI_AIUTANTE},
}

STRUMENTI_PARTITA = {
    "ripristina_erba": {"regione": [r for r in REGIONI if r != "tutto"]},
    "cambia_meteo": {"evento": ["pioggia", "normale"], "regione": REGIONI},
}

# Parametri dei comandi divini. Il bersaglio può essere una regione o una cella.
BERSAGLI = ["centro", "bordo_nord", "bordo_sud", "bordo_est", "bordo_ovest",
            "vicino_ai_conigli", "vicino_all_acqua"]
PUNTI_CARDINALI = ["nord", "sud", "est", "ovest"]
POSIZIONE_EVENTO = {
    "regione": {"enum": REGIONI_AIUTANTE, "default": None},
    "x": {"type": "integer", "minimum": 0, "maximum": MAP_SIZE - 1, "default": None},
    "y": {"type": "integer", "minimum": 0, "maximum": MAP_SIZE - 1, "default": None},
}

PARAMETRI_EVENTI = {
    "tornado": {
        "direzione": {"enum": PUNTI_CARDINALI},
        "partenza": {"enum": BERSAGLI, "default": "centro"},
        "larghezza": {"type": "integer", "minimum": 1, "maximum": 7, "default": 3},
        "durata_tick": {"type": "integer", "minimum": 1, "maximum": 16, "default": 8},
        "ferma_al_lago": {"type": "boolean", "default": False},
    },
    "fuoco": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "forma": {"enum": ["macchia", "striscia"], "default": "macchia"},
        "direzione": {"enum": PUNTI_CARDINALI, "default": "est"},
        "raggio": {"type": "integer", "minimum": 1, "maximum": 5, "default": 3},
        "durata_tick": {"type": "integer", "minimum": 1, "maximum": 8, "default": 4},
        "risparmia_riva": {"type": "boolean", "default": False},
    },
    "meteore": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "numero": {"type": "integer", "minimum": 1, "maximum": 3, "default": 1},
        "diametro": {"type": "integer", "minimum": 1, "default": None},
        "raggio": {"type": "integer", "minimum": 1, "default": 2},
        "distanza_minima": {"type": "integer", "minimum": 1, "maximum": 24, "default": 6},
        "durata_tick": {"type": "integer", "minimum": 1, "maximum": 8, "default": 4},
        "evita_acqua": {"type": "boolean", "default": False},
    },
    "epidemia": {
        "gravita": {"enum": ["lieve", "media", "grave"], "default": "media"},
        "ondate": {"type": "integer", "minimum": 1, "maximum": 3, "default": 1},
        "risparmia_letargo": {"type": "boolean", "default": False},
    },
    "ghiaccio": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "porzione": {"enum": ["tutto", *PUNTI_CARDINALI], "default": "tutto"},
        "durata_giorni": {"type": "integer", "minimum": 1, "maximum": 5, "default": 3},
        "massimo_celle": {"type": "integer", "minimum": 1, "maximum": 400, "default": 400},
    },
}


def parametri_evento(nome, args):
    """Restituisce i parametri completi, o solleva ValueError con il limite violato."""
    if not isinstance(args, dict):
        raise ValueError("Gli argomenti dell'evento devono essere un oggetto.")
    regole = {**POSIZIONE_EVENTO, **PARAMETRI_EVENTI[nome]}
    estranei = args.keys() - regole.keys()
    if estranei:
        raise ValueError(f"Parametri sconosciuti: {', '.join(sorted(estranei))}.")
    if ("x" in args) != ("y" in args):
        raise ValueError("Indica entrambe le coordinate: x (colonna) e y (riga).")
    if "x" not in args and "regione" not in args:
        raise ValueError(f"Indica una regione o le coordinate per {nome}.")
    completi = {}
    for arg, regola in regole.items():
        if arg not in args:
            if "default" not in regola:
                raise ValueError(f"Indica {arg} per {nome}.")
            completi[arg] = regola["default"]
            continue
        valore = args[arg]
        if "enum" in regola and valore not in regola["enum"]:
            raise ValueError(f"{arg}: scegli tra {', '.join(regola['enum'])}.")
        if regola.get("type") == "integer":
            minimo, massimo = regola["minimum"], regola.get("maximum")
            if type(valore) is not int or valore < minimo or (massimo is not None and valore > massimo):
                intervallo = f"da {minimo} a {massimo}" if massimo is not None else f"di almeno {minimo}"
                raise ValueError(f"{arg}: serve un intero {intervallo} per {nome}.")
        if regola.get("type") == "boolean" and type(valore) is not bool:
            raise ValueError(f"{arg}: indica vero o falso.")
        completi[arg] = valore
    return completi


def normalizza(chiamata):
    """Toglie gli argomenti vuoti. Non c'è nessun valore predefinito: una
    chiamata senza regione non passa il validatore (sezione 13.4)."""
    args = {k: v for k, v in chiamata.get("args", {}).items() if v not in (None, "")}
    return {"tool": chiamata.get("tool"), "args": args}


def valida(chiamata, strumenti=STRUMENTI):
    """None se la chiamata si può eseguire con questi strumenti, altrimenti il
    motivo del rifiuto."""
    nome, args = chiamata["tool"], chiamata["args"]
    if nome not in strumenti:
        return f"lo strumento {nome!r} non esiste"
    ammessi = strumenti[nome]
    for arg in ammessi:
        if arg not in args:
            return f"manca l'argomento {arg}"
    for arg, valore in args.items():
        if arg not in ammessi:
            return f"l'argomento {arg} non esiste per {nome}"
        if valore not in ammessi[arg]:
            return f"{valore!r} non è un valore ammesso per {arg}"
    return None
