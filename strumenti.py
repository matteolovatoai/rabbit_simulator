"""Il contratto degli strumenti e il validatore (PROGETTO.md, sezione 13).

Lo usano tutti gli interpreti, baseline e LLM: così il confronto misura solo
l'interprete, non la validazione.

Una chiamata è un dizionario: {"tool": "cambia_meteo", "args": {"evento": "pioggia", "regione": "nord"}}
"""

from world import MAP_SIZE, WEATHER_DAYS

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
    # due varchi collegati: dove i conigli di `da` sono più fitti e sull'erba di `a`
    "portale": {"da": REGIONI_AIUTANTE, "a": REGIONI_AIUTANTE},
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
        "larghezza": {"type": "integer", "minimum": 1, "default": 3},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 8},
        "ferma_al_lago": {"type": "boolean", "default": False},
    },
    "fuoco": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "forma": {"enum": ["macchia", "striscia"], "default": "macchia"},
        "direzione": {"enum": PUNTI_CARDINALI, "default": "est"},
        "raggio": {"type": "integer", "minimum": 1, "default": 3},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 4},
        "risparmia_riva": {"type": "boolean", "default": False},
    },
    "meteore": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "numero": {"type": "integer", "minimum": 1, "default": 1},
        "diametro": {"type": "integer", "minimum": 1, "default": None},
        "raggio": {"type": "integer", "minimum": 1, "default": 2},
        "distanza_minima": {"type": "integer", "minimum": 1, "default": 6},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 4},
        "evita_acqua": {"type": "boolean", "default": False},
    },
    "epidemia": {
        "effetto": {"enum": ["letale", "disorientamento", "inappetenza"], "default": "letale"},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 8},
        "gravita": {"enum": ["lieve", "media", "grave"], "default": "media"},
        "ondate": {"type": "integer", "minimum": 1, "default": 1},
        "risparmia_letargo": {"type": "boolean", "default": False},
    },
    "ghiaccio": {
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
        "porzione": {"enum": ["tutto", *PUNTI_CARDINALI], "default": "tutto"},
        "durata_giorni": {"type": "integer", "minimum": 1, "default": 3},
        "massimo_celle": {"type": "integer", "minimum": 1, "default": 400},
    },
}

LIVELLI_SFIDA = (1, 2, 3, 4)
POTERI_SFIDA = {
    **PARAMETRI_EVENTI,
    "rimuovi_erba": {
        "raggio": {"type": "integer", "minimum": 1, "default": 1},
    },
    "siccita": {"durata_giorni": {"type": "integer", "minimum": 1, "default": WEATHER_DAYS}},
    "cambia_meteo": {
        "evento": {"enum": ["pioggia", "siccita", "inverno", "caldo", "normale"]},
        "durata_giorni": {"type": "integer", "minimum": 1, "default": WEATHER_DAYS},
    },
    "distruggi_carote": {"bersaglio": {"enum": BERSAGLI, "default": "centro"},
                        "raggio": {"type": "integer", "minimum": 1, "default": None}},
    "terremoto": {"raggio": {"type": "integer", "minimum": 1, "default": None}},
    "ombra_permanente": {"attiva": {"type": "boolean", "default": True}},
    "buco_nero": {
        "raggio": {"type": "integer", "minimum": 1, "default": 10},
        "larghezza": {"type": "integer", "minimum": 1, "default": None},
        "altezza": {"type": "integer", "minimum": 1, "default": None},
        "intera_regione": {"type": "boolean", "default": False},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 4},
        "bersaglio": {"enum": BERSAGLI, "default": "centro"},
    },
    "voragine": {
        "direzione": {"enum": PUNTI_CARDINALI, "default": "est"},
        "lunghezza": {"type": "integer", "minimum": 1, "default": 8},
    },
    "lava": {
        "direzione": {"enum": PUNTI_CARDINALI},
        "durata_tick": {"type": "integer", "minimum": 1, "default": 8},
        "partenza": {"enum": BERSAGLI, "default": "centro"},
    },
    "portale": {},
}


def regole_evento(nome, poteri_distruttivi=False):
    if nome == "portale" and poteri_distruttivi:
        return {}
    if nome == "cambia_meteo" and poteri_distruttivi:
        return {**POSIZIONE_EVENTO, "regione": {"enum": REGIONI, "default": None}, **POTERI_SFIDA[nome]}
    if not poteri_distruttivi:
        return {**POSIZIONE_EVENTO, **PARAMETRI_EVENTI[nome]}
    regole = {**POSIZIONE_EVENTO, "regione": {"enum": REGIONI, "default": "centro"},
              "x_fine": POSIZIONE_EVENTO["x"], "y_fine": POSIZIONE_EVENTO["y"]}
    for arg, originale in POTERI_SFIDA[nome].items():
        regola = originale.copy()
        if nome == "meteore" and arg == "durata_tick":
            regola["minimum"] = 0
        if nome == "ghiaccio" and arg == "massimo_celle":
            regola["default"] = MAP_SIZE ** 2
        regole[arg] = regola
    return regole


def parametri_evento(nome, args, poteri_distruttivi=False):
    """Restituisce i parametri completi, o solleva ValueError con il limite violato."""
    if not isinstance(args, dict):
        raise ValueError("Gli argomenti dell'evento devono essere un oggetto.")
    regole = regole_evento(nome, poteri_distruttivi)
    estranei = args.keys() - regole.keys()
    if estranei:
        raise ValueError(f"Parametri sconosciuti: {', '.join(sorted(estranei))}.")
    if ("x" in args) != ("y" in args):
        raise ValueError("Indica entrambe le coordinate: x (colonna) e y (riga).")
    if ("x_fine" in args) != ("y_fine" in args) or ("x_fine" in args and "x" not in args):
        raise ValueError("Per un rettangolo indica tutte le coordinate: x, y, x_fine e y_fine.")
    if nome == "buco_nero" and ("larghezza" in args) != ("altezza" in args):
        raise ValueError("Per un buco nero rettangolare servono larghezza e altezza.")
    if not poteri_distruttivi and "x" not in args and "regione" not in args:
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
    if not isinstance(chiamata, dict) or not isinstance(chiamata.get("tool"), str):
        raise ValueError("La chiamata deve contenere il nome dello strumento.")
    args = chiamata.get("args", {})
    if not isinstance(args, dict):
        raise ValueError("Gli argomenti devono essere un oggetto JSON.")
    args = {k: v for k, v in args.items() if v not in (None, "")}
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

