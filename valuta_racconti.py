"""Misura della cronaca dell'aiutante: le regole decidono, un LLM racconta.

Sulla mappa della sfida, seed 1-4, 40 giorni con gli attacchi di
valuta_aiutante.py e i riflessi: a ogni turno dell'aiutante (ogni 5 giorni) il
Cronista raccoglie i fatti (attacchi, riflessi, azione del turno con il motivo,
come è cambiata la colonia) e l'LLM scrive la cronaca (aiutante.cronaca).
Controlli automatici su ogni cronaca:

- vuota: l'LLM non ha risposto o ha scritto niente;
- azioni raccontate: quante delle azioni dell'aiutante (turno e riflessi) la
  cronaca nomina con la loro regione;
- azione inventata: nomina un'azione dell'aiutante (fiume, pioggia, concime,
  tane, letargo, portale) che nei fatti non c'è;
- numero inventato: scrive un numero che nei fatti non c'è;
- frasi: al massimo aiutante.MAX_FRASI (il codice taglia);
- latenza.

    .venv/bin/python valuta_racconti.py            # Groq (chiave nel .env)
    .venv/bin/python valuta_racconti.py --locale   # LLM locale (Ollama)

Le cronache finiscono in risultati/aiutante/cronache_<provider>.jsonl. I fatti
sono gli stessi per i due provider: dipendono solo dai seed.
"""
import argparse
import json
import re
import time

import aiutante
from azioni import esegui
from strumenti import STRUMENTI_AIUTANTE
from valuta_aiutante import ATTACCHI, CARTELLA
from world import TICKS_PER_DAY, World

SEED = [1, 2, 3, 4]
GIORNI = 40
PAROLE = {"crea_acqua": r"\b(fium\w*|lag(o|hi))\b", "cambia_meteo": r"\b(piogg\w*|piov\w*|meteo)\b",
          "concime": r"\bconcim\w*", "scava_tane": r"\btan(a|e)\b", "letargo": r"\bletarg\w*",
          "portale": r"\bportal\w*"}


def fatti_delle_cronache(seed):
    """Per ogni turno dell'aiutante: (fatti in testo, azioni dell'aiutante del periodo)."""
    world = World(seed, survival=True)
    cronista = aiutante.Cronista(world)
    out, azioni = [], []
    while world.tick < GIORNI * TICKS_PER_DAY:
        giorno = world.tick // TICKS_PER_DAY + 1
        if world.tick % TICKS_PER_DAY == 0 and giorno in ATTACCHI:
            attacco = ATTACCHI[giorno]
            regione = aiutante.regione_colpita(world, attacco)
            cronista.comando(attacco, regione, esegui(world, attacco)["messaggio"])
            for chiamata in aiutante.riflesso(world, attacco, regione):
                esito = esegui(world, chiamata, STRUMENTI_AIUTANTE)
                cronista.azione("Riflesso dell'aiutante", chiamata, aiutante.riflesso.motivo, esito["messaggio"])
                azioni.append(chiamata)
        world.step()
        if aiutante.e_il_turno(world):
            for chiamata in aiutante.regole(world):
                esito = esegui(world, chiamata, STRUMENTI_AIUTANTE)
                cronista.azione("Azione del turno", chiamata, aiutante.regole.motivo, esito["messaggio"])
                azioni.append(chiamata)
            out.append((cronista.chiudi(world), azioni))
            azioni = []
    return out


def controlla(fatti, azioni, testo):
    basso, fatti_bassi = testo.lower(), fatti.lower()
    raccontate = sum(bool(re.search(PAROLE[a["tool"]], basso))
                     and any(v in basso for k, v in a["args"].items() if k in ("regione", "da", "a"))
                     for a in azioni)
    inventate = [t for t, p in PAROLE.items() if re.search(p, basso) and not re.search(p, fatti_bassi)]
    numeri_fatti = set(re.findall(r"\d+", fatti))
    numeri = [n for n in re.findall(r"\d+", testo) if n not in numeri_fatti]
    return {"vuota": not testo, "azioni": len(azioni), "raccontate": raccontate,
            "azioni_inventate": inventate, "numeri_inventati": numeri,
            "frasi": len(re.findall(r"[^.!?]+[.!?]+", testo))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--locale", action="store_true", help="cronache con Ollama invece che con Groq")
    provider = "locale" if ap.parse_args().locale else "groq"
    if provider == "groq":
        aiutante.configura("groq")
    elif not aiutante.ollama_pronto():
        raise SystemExit("Ollama non risponde o manca il modello locale")
    righe = []
    for seed in SEED:
        for fatti, azioni in fatti_delle_cronache(seed):
            t0 = time.perf_counter()
            testo = aiutante.cronaca(fatti, provider)
            righe.append({"seed": seed, "fatti": fatti, "cronaca": testo, **controlla(fatti, azioni, testo),
                          "latenza_s": round(time.perf_counter() - t0, 2)})
    CARTELLA.mkdir(parents=True, exist_ok=True)
    (CARTELLA / f"cronache_{provider}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in righe) + "\n")
    n = len(righe)
    lat = sorted(r["latenza_s"] for r in righe)
    print(f"{provider}: cronache {n}: vuote {sum(r['vuota'] for r in righe)}, "
          f"azioni raccontate {sum(r['raccontate'] for r in righe)}/{sum(r['azioni'] for r in righe)}, "
          f"con un'azione inventata {sum(bool(r['azioni_inventate']) for r in righe)}/{n}, "
          f"con un numero inventato {sum(bool(r['numeri_inventati']) for r in righe)}/{n}, "
          f"entro {aiutante.MAX_FRASI} frasi {sum(r['frasi'] <= aiutante.MAX_FRASI for r in righe)}/{n}, "
          f"latenza p50 {lat[n // 2]} s, max {lat[-1]} s")
    for r in righe:
        if r["azioni_inventate"] or r["numeri_inventati"]:
            print(f"  seed {r['seed']}: inventa {r['azioni_inventate'] or ''} {r['numeri_inventati'] or ''}: "
                  f"{r['cronaca']}")


if __name__ == "__main__":
    main()
