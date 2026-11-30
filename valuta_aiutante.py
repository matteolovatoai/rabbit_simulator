"""Misura degli aiutanti (metrica nel registro, decisa prima di scriverli).

Per ogni aiutante e per i seed 1-5: 40 giorni di mondo, gli stessi attacchi
all'inizio degli stessi giorni, l'aiutante che agisce ogni 40 passi. La
metrica è il numero di conigli vivi alla fine del giorno 40, in media sui seed.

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
from world import TICKS_PER_DAY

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


def partita(nome, seed):
    from world import World
    world = World(seed)
    scegli = aiutante.AIUTANTI[nome]
    memoria = aiutante.Memoria()   # la usa solo llm_memoria; per gli altri è solo un registro
    azioni, popolazione = [], []
    fine = GIORNI * TICKS_PER_DAY
    while world.tick < fine:
        if world.tick % TICKS_PER_DAY == 0:
            giorno = world.tick // TICKS_PER_DAY + 1
            if giorno in ATTACCHI:
                esegui(world, ATTACCHI[giorno])
        world.step()
        if world.tick % TICKS_PER_DAY == 0:
            popolazione.append(len(world.rabbits))
        if aiutante.e_il_turno(world) and world.tick < fine:
            accaduto = memoria.accaduto(world)
            chiamate = scegli(world, memoria)
            ultima = aiutante.llm_da_testo.ultima if nome.startswith("llm") else {}
            racconto = ultima.get("racconto", "")
            esito = esegui(world, chiamate[0], STRUMENTI_AIUTANTE) if chiamate else None
            messaggio = esito["messaggio"] if esito else "nessuna azione"
            memoria.registra(world, accaduto, chiamate[0] if chiamate else None, messaggio, racconto)
            azioni.append({"tick": world.tick, "conigli": len(world.rabbits),
                           "chiamata": chiamate[0] if chiamate else None,
                           "eseguita": bool(esito and esito["eseguita"]),
                           "messaggio": messaggio, "racconto": racconto,
                           "errore_api": ultima.get("errore")})
    return {"aiutante": nome, "seed": seed, "vivi_giorno_40": len(world.rabbits),
            "popolazione_per_giorno": popolazione, "azioni": azioni,
            "morti": {k.value: v for k, v in world.deaths.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="misura anche l'aiutante LLM (Groq)")
    ap.add_argument("--solo", help="misura solo questo aiutante")
    opzioni = ap.parse_args()
    nomi = ["nessuno", "a_caso", "regole"] + (["llm", "llm_memoria"] if opzioni.llm else [])
    if opzioni.solo:
        nomi = [opzioni.solo]
    if any(n.startswith("llm") for n in nomi):
        aiutante.configura("groq")
    CARTELLA.mkdir(parents=True, exist_ok=True)
    print(f"conigli vivi alla fine del giorno {GIORNI}, seed {SEED}")
    for nome in nomi:
        partite = [partita(nome, seed) for seed in SEED]
        with (CARTELLA / f"{nome}.jsonl").open("w") as f:
            for p in partite:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        vivi = [p["vivi_giorno_40"] for p in partite]
        rifiutate = sum(a["chiamata"] is not None and not a["eseguita"]
                        for p in partite for a in p["azioni"])
        errori = sum(bool(a["errore_api"]) for p in partite for a in p["azioni"])
        print(f"{nome:11} media {mean(vivi):6.1f}   per seed {vivi}   azioni non eseguite {rifiutate}"
              f"   errori API {errori}" + ("   <- NON VALIDA: rifare" if errori else ""), flush=True)


if __name__ == "__main__":
    main()
