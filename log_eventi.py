"""Formato comune dei log; gli esiti osservati non implicano causalità."""
import hashlib
import json
import logging
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone

ID_PARTITA = ContextVar("id_partita", default=None)


def impronta(dati):
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False,
                                    default=str).encode("utf-8")).hexdigest()


def scrivi(percorso, record):
    record = {"versione_log": 2, "timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "id_partita": ID_PARTITA.get(), **record}
    try:
        percorso.parent.mkdir(parents=True, exist_ok=True)
        with percorso.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as errore:
        logging.warning("Log %s non disponibile: %s", percorso, errore)


def stato_osservabile(world):
    return {"tick": world.tick, "conigli": len(world.rabbits),
            "cibo_totale": sum(r.food for r in world.rabbits),
            "morti_per_causa": {c.value: n for c, n in world.deaths.items()},
            "terreni": dict(Counter(t.name for row in world.tiles for t in row)),
            "estinzione": world.finished,
            "effetti_attivi": {k: len(getattr(world, k, ())) for k in (
                "fuoco_fine", "ombra", "meteore_in_volo", "buchi_neri",
                "tornado_attivi", "lava_attiva", "ondate_epidemia", "portali")}}


def differenza(prima, dopo):
    return {"conigli": dopo["conigli"] - prima["conigli"],
            "cibo_totale": dopo["cibo_totale"] - prima["cibo_totale"],
            "morti_per_causa": {k: dopo["morti_per_causa"].get(k, 0) - prima["morti_per_causa"].get(k, 0)
                                for k in prima["morti_per_causa"].keys() | dopo["morti_per_causa"].keys()},
            "terreni": {k: dopo["terreni"].get(k, 0) - prima["terreni"].get(k, 0)
                        for k in prima["terreni"].keys() | dopo["terreni"].keys()}}
