"""Il cattivo locale sceglie una mossa, che la sfida annuncia e applica all'alba."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

from aiutante import stato
from azioni import celle_di, esegui_attacco
from kit_llm import CONFIG
from world import TICKS_PER_DAY, Terrain

PRIMO_TURNO = 7
GIORNI_TRA_TURNI = 5
MODELLO_PREDEFINITO = CONFIG["ollama"]["modello"]
logger = logging.getLogger(__name__)


def prepara_turno(world, ultima_mossa):
    regioni = stato(world)
    mosse = {"passa": None}
    for regione, dati in regioni.items():
        dati["erba_bassa"] = sum(
            world.tiles[y][x] is Terrain.SHORT_GRASS for x, y in celle_di(regione, world.width)
        )
        if dati["erba_alta"]:
            mosse[f"incendio_{regione}"] = {
                "tool": "catastrofe", "args": {"tipo": "incendio", "regione": regione},
            }
        if dati["erba_bassa"] and dati["meteo"] != "siccita":
            mosse[f"siccita_{regione}"] = {
                "tool": "cambia_meteo", "args": {"evento": "siccita", "regione": regione},
            }
    riepilogo = {
        "giorno": world.day + 1,
        "stagione": world.season,
        "conigli_totali": len(world.rabbits),
        "epidemia_annunciata": world.epidemic_region,
        "ultima_mossa": ultima_mossa,
        "regioni": regioni,
        "mosse_disponibili": list(mosse),
    }
    return riepilogo, mosse


def scegli_mossa(riepilogo, modello):
    """Chiede una sola scelta a Ollama, con un client indipendente da Groq."""
    schema = {
        "type": "object",
        "properties": {"mossa": {"type": "string", "enum": riepilogo["mosse_disponibili"]}},
        "required": ["mossa"],
        "additionalProperties": False,
    }
    richiesta = Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps({
            "model": modello,
            "messages": [
                {"role": "system", "content": (
                    "Sei il cattivo di un simulatore di conigli. Scegli una mossa disponibile "
                    "per ridurre il cibo accessibile alla colonia. L'incendio trasforma l'erba "
                    "alta in erba bassa. La siccità rallenta la ricrescita per cinque giorni. "
                    "In una regione vuota l'effetto sulla colonia può essere minore. "
                    "Puoi passare se nessun attacco sarebbe efficace. Restituisci solo il JSON "
                    'con la chiave "mossa" e un valore presente in mosse_disponibili.'
                )},
                {"role": "user", "content": json.dumps(riepilogo, ensure_ascii=False)},
            ],
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "num_predict": 48},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(richiesta, timeout=15) as risposta:
        risultato = json.loads(json.load(risposta)["message"]["content"])
    if (not isinstance(risultato, dict) or risultato.keys() != {"mossa"}
            or not isinstance(risultato["mossa"], str)
            or risultato["mossa"] not in riepilogo["mosse_disponibili"]):
        raise ValueError("mossa del cattivo non valida")
    return risultato["mossa"]


class Cattivo:
    def __init__(self, modello=MODELLO_PREDEFINITO):
        self.modello = modello
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.in_attesa = None
        self.reset()

    def reset(self):
        if self.in_attesa is not None:
            self.in_attesa[0].cancel()
        self.in_attesa = None
        self.attacco = None
        self.ultima_mossa = None
        self.messaggio = f"Cattivo · primo turno al giorno {PRIMO_TURNO}"

    def chiudi(self):
        self.executor.shutdown(wait=False, cancel_futures=True)

    def prima_del_tick(self, world):
        """Applica l'attacco annunciato prima che i conigli agiscano all'alba."""
        if self.attacco is None or world.finished or (world.tick + 1) % TICKS_PER_DAY != 0:
            return
        giorno, chiamata = self.attacco
        if world.day + 2 == giorno:
            self.attacco = None
            esito = esegui_attacco(world, chiamata)
            self.messaggio = f"Cattivo · {esito['messaggio']}"

    def all_alba(self, world):
        if world.finished or world.tick % TICKS_PER_DAY != 0:
            return
        giorno = world.day + 1
        # Prepara al mattino precedente per lasciare un'intera giornata di preavviso.
        if giorno >= PRIMO_TURNO - 1 and (giorno + 1 - PRIMO_TURNO) % GIORNI_TRA_TURNI == 0:
            riepilogo, mosse = prepara_turno(world, self.ultima_mossa)
            future = self.executor.submit(scegli_mossa, riepilogo, self.modello)
            self.in_attesa = future, mosse
        elif self.in_attesa is not None:
            self.annuncia(giorno)

    def annuncia(self, giorno):
        future, mosse = self.in_attesa
        self.in_attesa = None
        mossa = "passa"
        motivo = ""
        if not future.done():
            future.cancel()
            motivo = " · tempo scaduto"
        else:
            try:
                scelta = future.result()
                if scelta not in mosse:
                    raise ValueError("mossa non disponibile")
                mossa = scelta
            except Exception as errore:
                logger.info("Ollama, turno del cattivo saltato: %s", errore)
                motivo = " · Ollama non disponibile" if isinstance(errore, OSError) else " · mossa invalida"
        self.ultima_mossa = mossa
        if mossa == "passa":
            self.messaggio = f"Cattivo · passa{motivo}"
            return
        chiamata = mosse[mossa]
        self.attacco = giorno + 1, chiamata
        azione, regione = mossa.replace("siccita", "siccità", 1).split("_", 1)
        self.messaggio = f"Cattivo · domani {azione} a {regione}"
