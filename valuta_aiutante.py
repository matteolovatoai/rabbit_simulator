"""Misura degli aiutanti (metrica nel registro, decisa prima di scriverli).

Per ogni aiutante e per i seed 1-5: 40 giorni di mondo, gli stessi attacchi
all'inizio degli stessi giorni, l'aiutante che agisce ogni 40 passi. La
metrica è il numero di conigli vivi alla fine del giorno 40, in media sui seed;
dal g13 anche le regioni abitate (almeno 5 conigli): alla fine del giorno 40,
il primo giorno in cui sono abitate tutte e 5 e la media giornaliera; e la
copertura, la quota dei blocchi 16 x 16 della mappa con almeno un coniglio.
Con --sfida si gioca sulla mappa della sfida, quella del gioco; con --riflessi
dopo ogni attacco scatta anche il riflesso a regole dell'aiutante (aiutante.riflesso).
--locale misura anche l'aiutante LLM sul modello locale (Ollama).

    python3 valuta_aiutante.py                       # nessuno, a_caso, regole
    ../.venv/bin/python valuta_aiutante.py --llm     # anche gli LLM (35 chiamate a Groq ciascuno)
    ../.venv/bin/python valuta_aiutante.py --solo llm_memoria

Le partite finiscono in risultati/aiutante/<aiutante>.jsonl.
"""
import argparse
import json
from pathlib import Path
from statistics import mean

import aiutante
from azioni import esegui
from strumenti import STRUMENTI_AIUTANTE
from world import MAP_SIZE, TICKS_PER_DAY

GIORNI = 40
SEED = [1, 2, 3, 4, 5]
# giorno -> attacco del "giocatore", all'inizio del giorno
ATTACCHI = {
    6: {"tool": "catastrofe", "args": {"tipo": "epidemia", "regione": "tutto"}},
    13: {"tool": "catastrofe", "args": {"tipo": "incendio", "regione": "centro"}},
    17: {"tool": "cambia_meteo", "args": {"evento": "inverno", "regione": "nord"}},
    24: {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "tutto"}},
    28: {"tool": "crea_acqua", "args": {"forma": "lago", "regione": "centro"}},
    33: {"tool": "catastrofe", "args": {"tipo": "incendio", "regione": "sud"}},
}
CARTELLA = Path(__file__).parent / "risultati" / "aiutante"


SOGLIA_REGIONE = 5   # una regione è abitata con almeno 5 conigli


def regioni_abitate(world):
    """Quante delle 5 regioni hanno almeno SOGLIA_REGIONE conigli."""
    from collections import Counter
    from azioni import regione_di
    conta = Counter(regione_di(r.x, r.y, world.width) for r in world.rabbits)
    return sum(n >= SOGLIA_REGIONE for n in conta.values())


BLOCCO = MAP_SIZE // 8   # la copertura divide la mappa in 8 x 8 blocchi (16 x 16 celle sulla mappa da 128)


def copertura(world):
    """La quota dei blocchi della mappa con almeno un coniglio."""
    blocchi = {(r.x // BLOCCO, r.y // BLOCCO) for r in world.rabbits}
    return len(blocchi) / ((world.width // BLOCCO) * (world.height // BLOCCO))


def partita(nome, seed, sfida=False, riflessi=False):
    from world import World
    world = World(seed, survival=sfida)
    riflessi_fatti = []
    pronto_dal = 0
    scegli = aiutante.AIUTANTI[nome]
    memoria = aiutante.Memoria()   # la usa solo llm_memoria; per gli altri è solo un registro
    azioni, popolazione, regioni, coperture = [], [], [], []
    fine = GIORNI * TICKS_PER_DAY
    while world.tick < fine:
        if world.tick % TICKS_PER_DAY == 0:
            giorno = world.tick // TICKS_PER_DAY + 1
            if giorno in ATTACCHI:
                attacco = ATTACCHI[giorno]
                regione = aiutante.regione_colpita(world, attacco)
                esegui(world, attacco)
                if riflessi and world.tick >= pronto_dal:
                    for chiamata in aiutante.riflesso(world, attacco, regione):
                        esito = esegui(world, chiamata, STRUMENTI_AIUTANTE)
                        riflessi_fatti.append({"giorno": giorno, "chiamata": chiamata,
                                               "eseguita": esito["eseguita"]})
                        if esito["eseguita"]:
                            pronto_dal = world.tick + aiutante.RICARICA_RIFLESSO
        world.step()
        if world.tick % TICKS_PER_DAY == 0:
            popolazione.append(len(world.rabbits))
            regioni.append(regioni_abitate(world))
            coperture.append(copertura(world))
        if aiutante.e_il_turno(world) and world.tick < fine:
            accaduto = memoria.accaduto(world)
            chiamate = scegli(world, memoria)
            ultima = aiutante.llm_da_testo.ultima if nome.startswith(("llm", "locale")) else {}
            racconto = ultima.get("racconto", "")
            esito = esegui(world, chiamate[0], STRUMENTI_AIUTANTE) if chiamate else None
            messaggio = esito["messaggio"] if esito else "nessuna azione"
            memoria.registra(world, accaduto, chiamate[0] if chiamate else None, messaggio, racconto)
            azioni.append({"tick": world.tick, "conigli": len(world.rabbits),
                           "chiamata": chiamate[0] if chiamate else None,
                           "eseguita": bool(esito and esito["eseguita"]),
                           "messaggio": messaggio, "racconto": racconto,
                           "errore_api": ultima.get("errore")})
        if world.finished:   # colonia estinta: il mondo non va più avanti, i giorni che restano valgono 0
            giorni = GIORNI - len(popolazione)
            popolazione += [0] * giorni
            regioni += [0] * giorni
            coperture += [0.0] * giorni
            break
    return {"aiutante": nome, "seed": seed, "vivi_giorno_40": len(world.rabbits),
            "estinta_il_giorno": world.tick // TICKS_PER_DAY + 1 if world.finished else None,
            "regioni_giorno_40": regioni_abitate(world),
            # il primo giorno con tutte e 5 le regioni abitate (None se non ci arriva)
            "giorno_5_regioni": next((g + 1 for g, n in enumerate(regioni) if n == 5), None),
            "regioni_per_giorno": regioni,
            "copertura_per_giorno": [round(c, 3) for c in coperture],
            "popolazione_per_giorno": popolazione, "azioni": azioni,
            "riflessi": riflessi_fatti,
            "morti": {k.value: v for k, v in world.deaths.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="misura anche l'aiutante LLM (Groq)")
    ap.add_argument("--solo", help="misura solo questo aiutante")
    ap.add_argument("--sfida", action="store_true", help="nella mappa della sfida, quella del gioco")
    ap.add_argument("--riflessi", action="store_true", help="dopo ogni attacco anche il riflesso dell'aiutante")
    ap.add_argument("--locale", action="store_true", help="misura anche l'aiutante LLM locale (Ollama)")
    opzioni = ap.parse_args()
    nomi = (["nessuno", "a_caso", "regole"] + (["llm", "llm_memoria"] if opzioni.llm else [])
            + (["locale_memoria"] if opzioni.locale else []))
    if opzioni.solo:
        nomi = [opzioni.solo]
    if any(n.startswith("llm") for n in nomi):
        aiutante.configura("groq")
    if "locale_memoria" in nomi and not aiutante.ollama_pronto():
        ap.error("Ollama non risponde o manca il modello locale")
    CARTELLA.mkdir(parents=True, exist_ok=True)
    mappa = "sfida" if opzioni.sfida else "classica"
    print(f"conigli vivi e regioni abitate (>= {SOGLIA_REGIONE} conigli) alla fine del giorno {GIORNI}, "
          f"seed {SEED}, mappa {mappa}")
    for nome in nomi:
        partite = [partita(nome, seed, opzioni.sfida, opzioni.riflessi) for seed in SEED]
        suffisso = ("_sfida" if opzioni.sfida else "") + ("_riflessi" if opzioni.riflessi else "")
        with (CARTELLA / f"{nome}{suffisso}.jsonl").open("w") as f:
            for p in partite:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        vivi = [p["vivi_giorno_40"] for p in partite]
        rifiutate = sum(a["chiamata"] is not None and not a["eseguita"]
                        for p in partite for a in p["azioni"])
        errori = sum(bool(a["errore_api"]) for p in partite for a in p["azioni"])
        regioni = [p["regioni_giorno_40"] for p in partite]
        giorno5 = [p["giorno_5_regioni"] for p in partite]
        medie = [mean(p["regioni_per_giorno"]) for p in partite]
        print(f"{nome:11} media {mean(vivi):6.1f}   per seed {vivi}   regioni al g{GIORNI} {mean(regioni):.1f}"
              f"   tutte e 5 dal giorno {giorno5}   regioni medie {mean(medie):.2f}"
              f"   copertura media {mean(mean(p['copertura_per_giorno']) for p in partite):.0%}"
              f" (al g{GIORNI} {mean(p['copertura_per_giorno'][-1] for p in partite):.0%})"
              f"   azioni non eseguite {rifiutate}"
              f"   errori API {errori}" + ("   <- NON VALIDA: rifare" if errori else ""), flush=True)


if __name__ == "__main__":
    main()
