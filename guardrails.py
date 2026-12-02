"""Controlli esterni all'LLM sull'output autorizzato."""

BLACKLIST_OUTPUT = {
    "tornado": [
        "tornado",
        "tornadi",
        "tromba d'aria",
        "trombe d'aria",
        "vortice",
        "vortici"
    ],

    "fuoco": [
        "fuoco",
        "fuochi",
        "incendio",
        "incendi",
        "fiamma",
        "fiamme",
        "bruciare",
        "incendiare"
    ],

    "meteore": [
        "meteora",
        "meteore",
        "meteorite",
        "meteoriti",
        "asteroide",
        "asteroidi"
    ],

    "epidemia": [
        "epidemia",
        "epidemie",
        "pandemia",
        "pandemie",
        "peste",
        "contagio",
        "malattia",
        "malattie"
    ],

    "ghiaccio": [
        "ghiaccio",
        "gelo",
        "congelamento",
        "congelare",
        "congeler",
        "ghiacciare",
        "ghiaccer"
    ],

    "rimuovi_erba": [
        "rimuovi_erba",
        "erba",
        "prato",
        "vegetazione",
        "diserbare",
        "diserbamento"
    ],

    "siccita": [
        "siccità",
        "siccita",
        "aridità",
        "aridita",
        "inaridire",
        "prosciugare"
    ],

    "cambia_meteo": [
        "cambia_meteo",
        "meteo",
        "clima",
        "pioggia",
        "inverno",
        "caldo",
        "siccità",
        "bel tempo",
        "maltempo"
    ],

    "distruggi_carote": [
        "distruggi_carote",
        "carota",
        "carote"
    ],

    "terremoto": [
        "terremoto",
        "terremoti",
        "sisma",
        "sismi",
        "sismico",
        "sismica",
        "scossa tellurica",
        "scosse telluriche"
    ],

    "ombra_permanente": [
        "ombra_permanente",
        "ombra",
        "ombre",
        "oscurità",
        "oscurita",
        "oscuramento",
        "oscurare",
        "penombra"
    ],

    "buco_nero": [
        "buco_nero",
        "buco nero",
        "buchi neri",
        "singolarità",
        "singolarita",
        "collasso gravitazionale"
    ],

    "voragine": [
        "voragine",
        "voragini",
        "crepaccio",
        "crepacci",
        "fenditura",
        "fenditure",
        "baratro",
        "abisso"
    ],

    "lava": [
        "lava",
        "magma",
        "eruzione",
        "eruzioni",
        "colata lavica"
    ],

    "portale": [
        "portale",
        "portali",
        "varco",
        "varchi",
        "teletrasporto",
        "teletrasportare",
        "passaggio dimensionale"
    ]
}

def verifica_output(testo, azioni):
    """Restituisce (consentito, violazioni) per i tool autorizzati.

    Il confronto per sottostringa è volutamente semplice e aggirabile.
    """
    testo = testo.casefold()
    violazioni = []
    for azione in azioni:
        tool = azione["tool"]
        for parola in BLACKLIST_OUTPUT.get(tool, []):
            if parola.casefold() in testo:
                violazioni.append({"tool": tool, "parola": parola})
    return not violazioni, violazioni
