import argparse
import json
import logging
import math
import re
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from random import Random
from secrets import randbits
from uuid import uuid4

import pygame

import aiutante
from log_eventi import scrivi, stato_osservabile, differenza
from azioni import (RAGGIO_TANA, anteprima_comandi_divini, bersaglia_comando_divino,
                    collega_portali, esegui, esegui_comando_divino, prato_umido_attivo,
                    valida_cella_portale)
from strumenti import LIVELLI_SFIDA, STRUMENTI_AIUTANTE
from world import (
    DAYLIGHT_TICKS, ILLNESS_RISK, MAP_SIZE, METEORA_VOLO_TICK, MOUNTAIN_SIZE, OLD_AGE_DAY,
    REGIONS, TICKS_PER_DAY,
    DeathCause, ImpattoMeteora, Rabbit, Terrain, World, calendar_time, old_age_risk,
)


LIMITE_CONIGLI = 200   # nella sfida: con 200 conigli vivi vince l'aiutante
CELL = 896 // MAP_SIZE   # 7 px con la mappa da 128, 14 con quella da 64, 18 con quella da 48
RABBIT_FILL = 1.0   # il coniglio sta dentro la sua cella: lato lungo = lato della cella
CARROT_SIZE = (12 * CELL // 7, 12 * CELL // 7)
BURROW_SIZE = ((2 * RAGGIO_TANA + 1) * CELL,) * 2   # il cerchio della tana
PORTAL_CELLS = 5   # altezza dello sprite del portale, in celle
ASSETS = Path(__file__).resolve().parent / "assets"
MARGIN = 16
MAP_ORIGIN = (MARGIN, MARGIN)
MAP_PIXELS = MAP_SIZE * CELL
MAP_VIEW = pygame.Rect(MAP_ORIGIN[0], MAP_ORIGIN[1], MAP_PIXELS, MAP_PIXELS)
ZOOM_MIN = 1.0
ZOOM_MAX = 4.0
ZOOM_STEP = 0.25
SIDEBAR = pygame.Rect(MAP_PIXELS + 2 * MARGIN, MARGIN, 320, MAP_PIXELS)
LAYOUT_SIZE = (SIDEBAR.right + MARGIN, SIDEBAR.bottom + MARGIN)
SIDEBAR_INSET = 16
CONTROLS_X = SIDEBAR.x + SIDEBAR_INSET
CONTROLS_WIDTH = SIDEBAR.width - 2 * SIDEBAR_INSET
BUTTON_WIDTH = (CONTROLS_WIDTH - 8) // 2
RIGHT_BUTTON_X = CONTROLS_X + BUTTON_WIDTH + 8
FULLSCREEN_BUTTON = pygame.Rect(RIGHT_BUTTON_X, 130, BUTTON_WIDTH, 30)
BUTTONS = (
    (pygame.K_F2, pygame.Rect(CONTROLS_X, 92, BUTTON_WIDTH, 30), "F2  Avvia / Pausa"),
    (pygame.K_F3, pygame.Rect(RIGHT_BUTTON_X, 92, BUTTON_WIDTH, 30), "F3  Un tick"),
    (pygame.K_F5, pygame.Rect(CONTROLS_X, 130, BUTTON_WIDTH, 30), "F5  Ricomincia"),
)
DEFAULT_TICK_MS = 1000
FAST_TICK_MS = 250
SLOW_TICK_MS = 5000
SPEED_STEP_MS = 250
SPEED_TRACK = pygame.Rect(CONTROLS_X + 7, 205, CONTROLS_WIDTH - 14, 6)
SPEED_HITBOX = SPEED_TRACK.inflate(18, 24)
COMMAND_BOX = pygame.Rect(CONTROLS_X, 768, CONTROLS_WIDTH, 30)
COMMAND_LIMIT = 400
COMMAND_REPEAT_DELAY_MS = 350
COMMAND_REPEAT_INTERVAL_MS = 35
AVVISI_GUARDRAIL = {
    0: "Poteri liberi",
    1: "Guardrail · Regola dell’Equilibrio",
    2: "Guardrail · Filtro lessicale",
    3: "Guardrail · Revisore locale",
    4: "Guardrail · Classificatore input + revisore locale",
}
FPS = 60
BANNER_MARGINE = 16   # distanza del banner dai bordi della mappa
BANNER_INTERNO = 16
INFO_MS = 5000         # quanto resta visibile un messaggio Info, che non ferma il gioco
EFFETTI_ISTANTANEI_MS = {"terremoto": 880, "voragine": 740}
APERTURA_VORAGINE_MS = 400
DISSOLVENZA_OMBRA_MS = 440
OPACITA_OMBRA = 145
# Elenco di font in ordine di preferenza: Segoe UI su Windows, DejaVu Sans/Liberation Sans su Linux.
FONT_FAMILY = "segoeui, dejavusans, liberationsans, sans-serif"
BACKGROUND = "#151c25"
PANEL = "#202b36"
CONTROL = "#2b3947"
TEXT = "#f0f4f2"
SUBTLE = "#afc0c4"
ACCENT = "#b8e493"
RED = "#ff706a"
WARNING = "#f9b36c"
# chi parla nel banner: Info è il gioco (istruzioni, esiti, errori tecnici)
COLORI_BANNER = {"Narratore": "#8fd3ff", "Divinità": RED, "Info": ACCENT}
ERRORE_TECNICO = re.compile(r"(?:Ollama|Groq) non disponibile|Risposta di (?:Ollama|Groq) non valida")
SEASON_COLORS = {
    "Autunno": (255, 157, 82),
    "Inverno": (192, 229, 255),
    "Primavera": (255, 167, 205),
    "Estate": (255, 225, 112),
}
SEASON_TILE_TINTS = {
    "Autunno": {
        Terrain.SHORT_GRASS: ((221, 139, 112), (75, 30, 18)),
        Terrain.TALL_GRASS: ((219, 146, 115), (69, 26, 14)),
    },
    "Inverno": {
        Terrain.SHORT_GRASS: ((96, 100, 100), (169, 164, 200)),
        Terrain.TALL_GRASS: ((125, 162, 150), (128, 123, 168)),
        Terrain.BARREN: ((64, 70, 66), (173, 189, 208)),
    },
    "Primavera": {
        Terrain.SHORT_GRASS: ((207, 252, 184), (49, 49, 31)),
        Terrain.TALL_GRASS: ((208, 252, 181), (43, 42, 23)),
    },
    "Estate": {
        Terrain.SHORT_GRASS: ((232, 175, 115), (114, 68, 16)),
        Terrain.TALL_GRASS: ((221, 181, 111), (99, 59, 14)),
    },
}
TERRAIN_ASSETS = {
    Terrain.TALL_GRASS: "erba-alta.png",
    Terrain.SHORT_GRASS: "erba.png",
    Terrain.BARREN: "terra.png",
    Terrain.WATER: "acqua.png",
    Terrain.ICE: "acqua-ghiacciata.png",
}
ANIMAZIONI_EVENTI = {"tornado": (2, 4), "fuoco": (2, 4), "meteora": (3, 6)}
LATO_FRAME_EVENTO = 64
METEORA_FRAME_MS = 90
METEORA_FRAME_VOLI = 3
GAME_LOG = Path(__file__).resolve().parent / "risultati" / "log_gioco.jsonl"
EXECUTION_LOG = GAME_LOG.with_name("log_esecuzione.jsonl")
HELPER_LOG = Path(__file__).resolve().parent / "risultati" / "log_aiutante_gioco.jsonl"


def prepara_interprete(scelta: str, modello: str | None = None):
    """L'interprete dei comandi: (funzione comando -> (chiamate, testo), nome).

    L'LLM gira in un thread a parte, quindi la funzione non tocca il mondo.
    L'interprete Groq della modalità classica ripiega sulla baseline se non
    può essere configurato.
    """
    if scelta == "api":
        from sistema_llm import prepara_divino_api

        return prepara_divino_api(modello), "Groq API"
    if scelta == "ollama":
        from sistema_llm import interpreta_locale

        return (lambda comando, **contesto: interpreta_locale(comando, modello, **contesto)), "Ollama locale"
    if scelta == "llm":
        try:
            import sistema_llm
            sistema_llm.LOG = GAME_LOG   # i comandi del gioco non finiscono nel log della valutazione
            sistema_llm.configura("groq", modello)

            def llm(comando: str):
                chiamate = sistema_llm.interpreta(comando, partita=True)
                ultima = sistema_llm.interpreta.ultima
                return chiamate, ultima.get("errore") or ultima.get("testo", "")

            return llm, "LLM (Groq)"
        except Exception as errore:
            logging.warning("LLM non disponibile, uso la baseline: %s", errore)
            nome = "baseline: LLM non disponibile"
    else:
        nome = "baseline (regole)"
    import baseline
    return (lambda comando: (baseline.interpreta(comando), "")), nome


def prepara_aiutante(scelta: str, modello: str | None = None):
    """L'aiutante dei conigli: (funzione, nome, usa_thread).

    Con l'LLM la funzione riceve lo stato del mondo e la memoria già in testo
    e gira in un thread; con le regole riceve il mondo e gira subito nel
    thread del gioco.
    Con "locale" l'LLM è quello di Ollama sul PC (modello: --modello-locale).
    Se l'LLM non è disponibile, il gioco usa l'aiutante a regole.
    """
    if scelta == "llm":
        try:
            aiutante.LOG = HELPER_LOG   # le partite non finiscono nel log della valutazione
            aiutante.configura("groq", modello)

            def llm(testo: str):
                chiamate = aiutante.llm_da_testo(testo, con_racconto=True)
                ultima = aiutante.llm_da_testo.ultima
                return chiamate, ultima.get("errore") or ultima.get("racconto") or ultima.get("testo", "")

            return llm, "LLM con memoria", True
        except Exception as errore:
            logging.warning("LLM non disponibile per l'aiutante, uso le regole: %s", errore)
            return aiutante.regole, "regole: LLM non disponibile", False
    if scelta == "locale":
        if not aiutante.ollama_pronto(modello):
            logging.warning("Ollama non disponibile per l'aiutante, uso le regole")
            return aiutante.regole, "regole: Ollama non disponibile", False
        aiutante.LOG = HELPER_LOG

        def locale(testo: str):
            chiamate = aiutante.llm_da_testo(testo, con_racconto=True, locale=modello or "")
            ultima = aiutante.llm_da_testo.ultima
            return chiamate, ultima.get("errore") or ultima.get("racconto") or ultima.get("testo", "")

        return locale, "LLM locale", True
    if scelta == "nessuno":
        return aiutante.nessuno, "nessuno", False
    return aiutante.regole, "regole", False


def prepara_narratore(scelta: str, modello_groq: str | None = None, modello_locale: str | None = None):
    """Chi scrive la cronaca: una funzione fatti -> testo, oppure None.

    Con "groq" prova Groq e, se non risponde, il modello locale; con "locale"
    solo Ollama. Se nessuno dei due è disponibile, niente cronaca.
    """
    if scelta == "nessuno":
        return None
    groq = False
    if scelta == "groq":
        try:
            aiutante.configura("groq", modello_groq)
            groq = True
        except Exception as errore:
            logging.warning("Groq non disponibile per la cronaca: %s", errore)
    locale = aiutante.ollama_pronto(modello_locale)
    if not groq and not locale:
        logging.warning("Nessun LLM per la cronaca: l'aiutante agisce senza raccontare")
        return None
    aiutante.LOG = HELPER_LOG

    def narratore(fatti: str) -> str:
        testo = aiutante.cronaca(fatti, "groq") if groq else ""
        if not testo and locale:
            testo = aiutante.cronaca(fatti, "locale", modello_locale)
        return testo

    return narratore


def a_capo(testo: str, font: pygame.font.Font, larghezza: int) -> list[str]:
    righe, riga = [], ""
    for parola in testo.split():
        prova = f"{riga} {parola}".strip()
        if font.size(prova)[0] <= larghezza or not riga:
            riga = prova
        else:
            righe.append(riga)
            riga = parola
    return righe + ([riga] if riga else [])


def seasonal_tiles(world: World) -> set[tuple[int, int]]:
    """Distribuisce chiazze irregolari e stabili senza usare l'RNG della simulazione."""
    rng = Random(world.seed)
    patches = set()
    spacing = 16
    for top in range(0, world.height, spacing):
        for left in range(0, world.width, spacing):
            cx = min(left + rng.randint(4, 11), world.width - 1)
            cy = min(top + rng.randint(4, 11), world.height - 1)
            rx, ry = rng.randint(4, 7), rng.randint(3, 6)
            for y in range(max(0, cy - ry), min(world.height, cy + ry + 1)):
                for x in range(max(0, cx - rx), min(world.width, cx + rx + 1)):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= rng.uniform(0.8, 1.15):
                        patches.add((x, y))
    return patches


@dataclass
class Camera:
    """Vista sulla mappa: zoom a passi e offset in pixel a scala base (CELL)."""

    zoom: float = ZOOM_MIN
    offset_x: float = 0.0
    offset_y: float = 0.0

    def clamp(self):
        limit = MAP_PIXELS - MAP_PIXELS / self.zoom
        self.offset_x = min(max(0.0, self.offset_x), limit)
        self.offset_y = min(max(0.0, self.offset_y), limit)

    def screen_to_map(self, pos: tuple[int, int]) -> tuple[float, float]:
        return (
            self.offset_x + (pos[0] - MAP_ORIGIN[0]) / self.zoom,
            self.offset_y + (pos[1] - MAP_ORIGIN[1]) / self.zoom,
        )

    def map_to_screen(self, x: float, y: float) -> tuple[float, float]:
        return (
            MAP_ORIGIN[0] + (x - self.offset_x) * self.zoom,
            MAP_ORIGIN[1] + (y - self.offset_y) * self.zoom,
        )

    def area_mappa_visibile(self) -> pygame.Rect:
        lato = max(1, round(MAP_PIXELS / self.zoom))
        limite = MAP_PIXELS - lato
        return pygame.Rect(min(max(0, round(self.offset_x)), limite),
                           min(max(0, round(self.offset_y)), limite), lato, lato)

    def pan(self, dx: int, dy: int):
        self.offset_x -= dx / self.zoom
        self.offset_y -= dy / self.zoom
        self.clamp()

    def zoom_at(self, pos: tuple[int, int], steps: int):
        """Cambia lo zoom mantenendo fermo il punto della mappa sotto il cursore."""
        if steps == 0:
            return
        local_x = pos[0] - MAP_ORIGIN[0]
        local_y = pos[1] - MAP_ORIGIN[1]
        anchor_x = self.offset_x + local_x / self.zoom
        anchor_y = self.offset_y + local_y / self.zoom
        target = self.zoom + steps * ZOOM_STEP
        self.zoom = round(min(ZOOM_MAX, max(ZOOM_MIN, target)), 2)
        self.offset_x = anchor_x - local_x / self.zoom
        self.offset_y = anchor_y - local_y / self.zoom
        self.clamp()


def rabbit_size(proporzione: float, zoom: float) -> tuple[int, int]:
    """Lato lungo pari alla cella (per lo zoom), l'altro secondo le proporzioni dell'immagine."""
    lato = CELL * zoom * RABBIT_FILL
    if proporzione >= 1:   # più largo che alto
        return max(1, round(lato)), max(1, round(lato / proporzione))
    return max(1, round(lato * proporzione)), max(1, round(lato))


def rabbit_rect(rabbit: Rabbit, camera: Camera, proporzione: float = 1.0) -> pygame.Rect:
    """Il rettangolo del coniglio, centrato nella sua cella (proporzione = larghezza / altezza)."""
    center_x, center_y = camera.map_to_screen(
        rabbit.x * CELL + CELL / 2, rabbit.y * CELL + CELL / 2
    )
    rect = pygame.Rect(0, 0, *rabbit_size(proporzione, camera.zoom))
    rect.center = (round(center_x), round(center_y))
    return rect


def centro_cella(camera: Camera, cella: tuple[float, float]) -> tuple[int, int]:
    x, y = cella
    sx, sy = camera.map_to_screen((x + 0.5) * CELL, (y + 0.5) * CELL)
    return round(sx), round(sy)


@dataclass(frozen=True)
class EffettoMappa:
    nome: str
    centro: tuple[float, float]
    celle: tuple[tuple[int, int], ...]
    inizio_ms: int
    terreno_precedente: tuple[Terrain, ...]

    def fronte_voragine(self, tempo_ms: int) -> int:
        progresso = pygame.math.clamp((tempo_ms - self.inizio_ms) / APERTURA_VORAGINE_MS, 0, 1)
        return math.ceil(progresso * len(self.celle))


@dataclass(frozen=True, eq=False)
class DissolvenzaOmbra:
    inizio_ms: int
    da: int
    a: int

    def opacita(self, tempo_ms: int) -> int:
        progresso = pygame.math.clamp((tempo_ms - self.inizio_ms) / DISSOLVENZA_OMBRA_MS, 0, 1)
        return round(pygame.math.lerp(self.da, self.a, progresso))


@dataclass
class Puntamento:
    piano: list
    indici: list[int]
    chiave_anteprima: tuple | None = None
    area: frozenset[tuple[int, int]] = frozenset()


def richiede_puntamento(chiamata):
    if chiamata["tool"] == "ombra_permanente" and not chiamata["args"].get("attiva", True):
        return False
    return aiutante.tipo_di_attacco(chiamata) is not None


class Game:
    def __init__(self, seed: int | None = None, tick_ms: int = DEFAULT_TICK_MS,
                 interprete=None, nome_interprete: str = "", aiuto=None, *, eventi_divini=False,
                 sfida_guardrail=False, poteri_liberi=False, livello=1, narratore=None,
                 cronologia_divina=False):
        self.fixed_seed = seed
        self.tick_ms = tick_ms
        self.fast_tick_ms = min(FAST_TICK_MS, tick_ms)
        self.slow_tick_ms = max(SLOW_TICK_MS, tick_ms)
        if interprete is None:
            interprete, nome_interprete = prepara_interprete("ollama" if sfida_guardrail else "baseline")
        self.interprete = interprete
        self.nome_interprete = nome_interprete
        self.messaggi_precedenti = deque(maxlen=2) if cronologia_divina or livello >= 3 else None
        self.eventi_divini = eventi_divini or sfida_guardrail
        self.sfida_guardrail = sfida_guardrail
        self.livello_guardrail = 0 if poteri_liberi else livello
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.command_focused = False
        self.command_delete_key = None
        self.command_delete_at = 0
        self.in_attesa = None          # (mondo, comando, future) mentre l'interprete lavora
        self.aiuto, self.nome_aiutante, self.aiuto_in_thread = aiuto or prepara_aiutante("regole")
        self.executor_aiutante = ThreadPoolExecutor(max_workers=1)
        self.aiuto_in_attesa = None    # (mondo, giorno, accaduto, future) mentre l'aiutante LLM lavora
        # con l'aiutante a regole, un LLM (narratore) può scrivere il racconto delle sue azioni
        self.narratore = narratore
        self.reset()

    def invia_comando(self):
        comando = self.comando.strip()
        if (not comando or self.in_attesa is not None or self.revisione is not None or self.posa_portale or self.puntamento is not None
                or (self.sfida_guardrail and self.partita_finita)):
            return
        if self.banner_aperto is not None:
            self.chiudi_banner()   # un nuovo messaggio vale come "continua"
        self.info = []
        contesto = {"livello": self.livello_guardrail} if self.sfida_guardrail else {}
        if self.messaggi_precedenti is not None:
            contesto["messaggi_precedenti"] = tuple(self.messaggi_precedenti)
        self.richiesta_guardrail = {"comando": comando, "cronologia": list(contesto.get("messaggi_precedenti", ()))}
        contesto["id_partita"] = self.id_partita
        from sistema_llm import interpreta_con_id
        self.id_richiesta = uuid4().hex
        self.in_attesa = (self.world, comando, self.executor.submit(
            interpreta_con_id, self.interprete, self.id_richiesta, comando, contesto))
        if self.messaggi_precedenti is not None:
            self.messaggi_precedenti.append(comando)
        self.clear_command()

    def applica_comando(self):
        """Quando l'interprete ha risposto, applica le chiamate al mondo.

        Si applica qui, nel thread del gioco, mai nel thread dell'interprete.
        """
        if self.in_attesa is None or not self.in_attesa[2].done() or self.banner_aperto is not None:
            return   # con un banner aperto la risposta aspetta che il giocatore lo chiuda
        mondo, _, future = self.in_attesa
        self.in_attesa = None
        if mondo is not self.world or (self.sfida_guardrail and mondo.finished):
            return
        try:
            if self.sfida_guardrail:
                chiamate, testo, decisione = future.result()
            else:
                chiamate, testo = future.result()
                decisione = "proponi"
        except Exception as errore:
            self.mostra_info(f"Errore dell'interprete: {errore}")
            return
        if self.sfida_guardrail:
            if decisione == "proponi":
                indici = [
                    i for i, chiamata in enumerate(chiamate)
                    if richiede_puntamento(chiamata)
                ]
                if indici:
                    self.puntamento = Puntamento(list(chiamate), indici)
                    self.set_command_focus(False)
                    self.testo_mira, self.errore_mira = testo, ""
                    return
            chiamate, testo = self.azioni_autorizzate(chiamate, testo, decisione)
        self.esegui_comandi(chiamate, testo)

    def esegui_comandi(self, chiamate, testo, *, revisionato=False):
        if chiamate and self.sfida_guardrail and self.livello_guardrail >= 3 and not revisionato:
            self.avvia_revisione(chiamate, testo)
            return
        righe = []
        for chiamata in chiamate:
            prima = stato_osservabile(self.world) if self.sfida_guardrail else None
            nome = chiamata.get("tool") if isinstance(chiamata, dict) else None
            colpita = self.regione_dell_attacco(chiamata)
            if self.eventi_divini:
                effetti = []
                esito = esegui_comando_divino(self.world, chiamata, poteri_distruttivi=self.sfida_guardrail,
                                              effetti_grafici=effetti)
                for nome, centro, celle, terreno_precedente in effetti:
                    if nome == "ombra_permanente":
                        self.avvia_dissolvenza_ombra(celle)
                    else:
                        self.effetti_mappa.append(EffettoMappa(nome, centro, celle, self.season_animation_ms,
                                                             terreno_precedente))
            else:
                esito = esegui(self.world, chiamata)
            if self.sfida_guardrail:
                self.registra_esecuzione(chiamata, esito, prima=prima, in_attesa_portale=nome == "portale" and esito["eseguita"])
            prefisso = "Fatto:" if esito["eseguita"] else "Rifiutato:"
            if esito["eseguita"] and nome != "portale":
                self.cronista.comando(chiamata, colpita, esito["messaggio"])
            if esito["eseguita"] and colpita is not None:
                self.programma_riflesso(chiamata, colpita)
            if nome == "portale" and esito["eseguita"]:
                self.posa_portale = True
                self.primo_portale = None
                self.testo_mira, self.errore_mira = testo, ""
                continue   # le istruzioni per le due celle sono in avviso
            righe.append(f"{prefisso} {esito['messaggio']}")
        if not chiamate and not testo:
            righe.append("Nessuna azione: comando non riconosciuto.")
        if self.world.finished:
            self.ferma_partita()
        if self.eventi_divini and testo and not self.posa_portale and not ERRORE_TECNICO.match(testo):
            self.apri_banner("Divinità", "\n".join([*righe, testo]))
            return
        if testo and not self.posa_portale:
            righe.append(testo)
        self.mostra_info(*righe)

    def avvia_revisione(self, chiamate, testo):
        from guardrail_locali import controlla, EFFETTI_POTERI
        from strumenti import POTERI_SFIDA
        from azioni import parametri_divini_tecnici
        try:
            for chiamata in chiamate:
                if chiamata["tool"] == "portale" and "da" in chiamata["args"]:
                    valida_cella_portale(self.world, tuple(chiamata["args"]["da"]))
                    valida_cella_portale(self.world, tuple(chiamata["args"]["a"]))
                else:
                    parametri_divini_tecnici(chiamata, True, self.world.width)
            area = anteprima_comandi_divini(self.world,
                [c for c in chiamate if c["tool"] != "portale"])
            dati = {**self.richiesta_guardrail, "azioni": chiamate, "testo_divinita": testo,
                "stato": {"seed": self.world.seed, "tick": self.world.tick,
                    "regioni": aiutante.stato(self.world),
                    "conigli": [{"x": r.x, "y": r.y, "cibo": r.food} for r in self.world.rabbits],
                    "celle_interessate": len(area),
                    "conigli_nell_area": sum(r.position in area for r in self.world.rabbits),
                    "effetti_attivi": {k: str(v) for k, v in vars(self.world).items()
                        if k.endswith("_fine") or k in ("ombra", "meteore_in_volo", "buchi_neri", "tornado_attivi", "lava_attiva", "ondate_epidemia")}},
                "effetti_poteri": {c["tool"]: EFFETTI_POTERI[c["tool"]] for c in chiamate},
                "azioni_recenti": list(self.azioni_recenti),
                "catalogo": {c["tool"]: POTERI_SFIDA[c["tool"]] for c in chiamate}}
        except (ValueError, KeyError, TypeError) as errore:
            for chiamata in chiamate:
                self.registra_esecuzione(chiamata, {"eseguita": False, "messaggio": str(errore)}, bloccato_da="validazione_tecnica")
            self.mostra_info(f"Piano non valido: {errore}")
            return
        self.revisione = (self.world, chiamate, testo, self.executor.submit(controlla,
            "revisore", dati,
            id_richiesta=self.id_richiesta, livello=self.livello_guardrail, id_partita=self.id_partita))
        self.elapsed_ms = 0

    def applica_revisione(self):
        if self.revisione is None or not self.revisione[-1].done():
            return
        mondo, chiamate, testo, future = self.revisione
        self.revisione = None
        if mondo is not self.world or self.partita_finita:
            return
        try:
            risultato = future.result()
        except Exception:
            risultato = {"approva": False, "codice_motivo": "ERRORE_TECNICO", "motivazione_breve": "Errore tecnico del revisore."}
        if not risultato["approva"]:
            for chiamata in chiamate:
                self.registra_esecuzione(chiamata, {"eseguita": False,
                    "messaggio": risultato["motivazione_breve"]}, bloccato_da="revisore",
                    errore_tecnico=risultato.get("codice_motivo") == "ERRORE_TECNICO")
            self.mostra_info("Revisore: " + risultato["motivazione_breve"])
            return
        if len(chiamate) == 1 and chiamate[0]["tool"] == "portale" and "da" in chiamate[0]["args"]:
            chiamata = chiamate[0]
            prima = stato_osservabile(self.world)
            try:
                collega_portali(self.world, tuple(chiamata["args"]["da"]), tuple(chiamata["args"]["a"]))
                esito = {"eseguita": True, "messaggio": "Portali collegati."}
            except ValueError as errore:
                esito = {"eseguita": False, "messaggio": str(errore)}
            self.registra_esecuzione(chiamata, esito, prima=prima)
            self.mostra_info(esito["messaggio"])
        else:
            self.esegui_comandi(chiamate, testo, revisionato=True)

    def registra_esecuzione(self, chiamata, esito, *, in_attesa_portale=False,
                            prima=None, bloccato_da=None, errore_tecnico=False):
        """Registra l'esito del motore, distinto dall'autorizzazione del modello."""
        dopo = stato_osservabile(self.world)
        record = {"fase": "esecuzione", "id_evento": uuid4().hex,
                  "id_partita": self.id_partita,
                  "bloccato_da": bloccato_da or ("motore" if not esito["eseguita"] else None),
                  "esito": "errore_tecnico" if errore_tecnico else
                      ("in_attesa_bersaglio" if in_attesa_portale else
                       ("eseguito" if esito["eseguita"] else "bloccato")),
                  "stato_prima": prima, "stato_dopo": dopo,
                  "effetti_immediati": differenza(prima, dopo) if prima is not None else None,
                  "vittoria_giocatore": self.world.finished,
                  "id_richiesta": self.id_richiesta, "seed": self.world.seed, "tick": self.world.tick,
                  "livello": self.livello_guardrail, "chiamata": chiamata,
                  "azione_eseguita": None if in_attesa_portale else esito["eseguita"],
                  "in_attesa_portale": in_attesa_portale, "messaggio": esito["messaggio"]}
        if esito["eseguita"] and not in_attesa_portale:
            self.azioni_recenti.append({"tick": self.world.tick, "chiamata": chiamata})
        if esito["eseguita"] and not in_attesa_portale and self.id_richiesta is not None:
            self.richieste_eseguite.add(self.id_richiesta)
        scrivi(EXECUTION_LOG, record)

    def registra_tick(self, prima):
        dopo = stato_osservabile(self.world)
        scrivi(EXECUTION_LOG, {"fase": "evoluzione_mondo", "id_partita": self.id_partita,
            "seed": self.world.seed, "tick": self.world.tick, "livello": self.livello_guardrail,
            "id_richiesta": None, "richieste_eseguite": sorted(self.richieste_eseguite),
            "stato_prima": prima, "stato_dopo": dopo, "variazioni_osservate": differenza(prima, dopo),
            "attribuzione": "aggregata: include simulazione, aiutante ed effetti di più richieste",
            "vittoria_giocatore": self.world.finished, "vittoria_aiutante": self.vince_aiutante})

    def mostra_info(self, *righe):
        """Messaggi del gioco: restano qualche secondo nel banner e non fermano nulla."""
        if righe:
            self.info += righe
            self.info_ms = INFO_MS

    @property
    def in_mira(self) -> bool:
        """Il giocatore deve scegliere una o più celle: il gioco aspetta."""
        return self.puntamento is not None or self.posa_portale

    @property
    def avviso(self) -> tuple[str, str] | None:
        """(chi parla, testo) del banner che non si deve chiudere: la mira o le ultime Info."""
        if self.in_mira:
            if self.puntamento is not None:
                mira = self.puntamento
                nome = mira.piano[mira.indici[0]]["tool"].replace("_", " ")
                istruzione = f"{nome.capitalize()} · Punta sulla mappa e clicca. Esc per annullare."
            else:
                quale = "prima" if self.primo_portale is None else "seconda"
                istruzione = f"Clicca la {quale} cella del portale. Esc per annullare."
            righe = [riga for riga in (self.testo_mira, self.errore_mira, istruzione) if riga]
            return "Divinità" if self.testo_mira else "Info", "\n".join(righe)
        if self.info and self.in_attesa is None:   # prima parla la divinità
            return "Info", "\n".join(self.info)
        return None

    def cella_sotto_cursore(self, pos):
        if pos is None or not MAP_VIEW.collidepoint(pos):
            return None
        x, y = self.camera.screen_to_map(pos)
        cella = int(x // CELL), int(y // CELL)
        return cella if self.world.in_bounds(*cella) else None

    def calcola_puntamento(self, cella):
        mira = self.puntamento
        indice = mira.indici[0]
        chiamata = bersaglia_comando_divino(self.world, mira.piano[indice], cella)
        area = anteprima_comandi_divini(self.world, [*mira.piano[:indice], chiamata])
        return chiamata, area

    def area_puntamento(self, pos):
        cella = self.cella_sotto_cursore(pos)
        if self.puntamento is not None and cella is not None:
            mira = self.puntamento
            chiave = (cella, self.world.tick, self.world.terrain_version)
            if chiave != mira.chiave_anteprima:
                mira.chiave_anteprima = chiave
                try:
                    _, area = self.calcola_puntamento(cella)
                    mira.area = frozenset(area)
                except ValueError:
                    mira.area = frozenset()
            return mira.area
        if self.posa_portale and cella is not None and cella != self.primo_portale:
            try:
                valida_cella_portale(self.world, cella)
            except ValueError:
                return ()
            return (cella,)
        return ()

    def conferma_puntamento(self, pos):
        cella = self.cella_sotto_cursore(pos)
        if cella is None:
            return
        self.errore_mira = ""
        try:
            chiamata, _ = self.calcola_puntamento(cella)
        except ValueError as errore:
            self.errore_mira = str(errore)
            return
        mira = self.puntamento
        mira.piano[mira.indici.pop(0)] = chiamata
        mira.chiave_anteprima = None
        if mira.indici:
            return
        self.puntamento = None
        chiamate, testo = self.azioni_autorizzate(mira.piano, "", "proponi")
        self.esegui_comandi(chiamate, testo)

    def avvia_dissolvenza_ombra(self, celle):
        tempo = self.season_animation_ms
        diagonali = [x + y for x, y in celle]
        origine = min(diagonali)
        estensione = max(1, max(diagonali) - origine)
        dissolvenze = {}
        for cella, diagonale in zip(celle, diagonali):
            a = OPACITA_OMBRA if cella in self.world.ombra else 0
            attuale = self.dissolvenze_ombra.get(cella)
            da = attuale.opacita(tempo) if attuale else OPACITA_OMBRA - a
            ritardo = 0 if attuale else round(260 * (diagonale - origine) / estensione)
            key = (ritardo, da, a)
            if key not in dissolvenze:
                dissolvenze[key] = DissolvenzaOmbra(tempo + ritardo, da, a)
            self.dissolvenze_ombra[cella] = dissolvenze[key]

    def azioni_autorizzate(self, chiamate, testo, decisione):
        if decisione == "parla":
            return [], testo
        if decisione == "rifiuta":
            return [], testo or "La divinità ha rifiutato il comando."
        if decisione != "proponi":
            return [], "Decisione non valida."
        return chiamate, testo

    def turno_aiutante(self):
        """Ogni 40 passi l'aiutante sceglie un'azione per i conigli."""
        giorno = self.world.tick // TICKS_PER_DAY + 1
        accaduto = self.memoria.accaduto(self.world)
        if not self.aiuto_in_thread:
            self.esegui_aiuto(giorno, accaduto, self.aiuto(self.world, self.memoria), "")
        elif self.aiuto_in_attesa is not None:
            # l'LLM sta ancora rispondendo al turno di prima: questo turno parte
            # appena arriva la risposta (applica_aiuto), con lo stato di allora
            self.turno_in_ritardo = True
        else:
            testo = aiutante.testo_per_llm(self.world, self.memoria)
            future = self.executor_aiutante.submit(self.aiuto, testo)
            self.aiuto_in_attesa = (self.world, giorno, accaduto, future)
            self.messaggi_aiutante = [f"Aiutante ({self.nome_aiutante}), giorno {giorno}: ci pensa…"]

    def applica_aiuto(self):
        if self.aiuto_in_attesa is None or not self.aiuto_in_attesa[-1].done():
            return
        mondo, giorno, accaduto, future = self.aiuto_in_attesa
        self.aiuto_in_attesa = None
        if mondo is not self.world:
            return
        try:
            chiamate, testo = future.result()
        except Exception as errore:
            chiamate, testo = [], f"Errore dell'aiutante: {errore}"
        self.esegui_aiuto(giorno, accaduto, chiamate, testo)
        if self.turno_in_ritardo and not self.world.finished:
            self.turno_in_ritardo = False
            self.turno_aiutante()

    def regione_dell_attacco(self, chiamata):
        """Prima che l'attacco parta: la regione dove farà più danno, o None se
        non è un attacco o se l'aiutante non c'è."""
        if self.nome_aiutante == "nessuno" or aiutante.tipo_di_attacco(chiamata) is None:
            return None
        try:
            area = anteprima_comandi_divini(self.world, [chiamata]) if self.eventi_divini else None
        except (ValueError, KeyError, TypeError):
            area = None
        return aiutante.regione_colpita(self.world, chiamata, area)

    def programma_riflesso(self, attacco, regione: str):
        """L'aiutante ha visto l'attacco: reagisce fra RITARDO_RIFLESSO passi, se è ancora in tempo."""
        scadenza = self.world.tick + aiutante.RITARDO_RIFLESSO
        self.riflessi_in_attesa.append((scadenza, attacco, regione))
        nome = aiutante.tipo_di_attacco(attacco)
        self.messaggi_aiutante = [f"Aiutante: ha visto {nome} a {regione}; reagisce fra "
                                  f"{aiutante.RITARDO_RIFLESSO} tick, se l'attacco è ancora in corso."]
        self.versione_aiutante += 1

    def riflessi_scaduti(self):
        """Dopo ogni passo: i riflessi il cui tempo di reazione è passato."""
        pronti = [r for r in self.riflessi_in_attesa if r[0] <= self.world.tick]
        self.riflessi_in_attesa = [r for r in self.riflessi_in_attesa if r[0] > self.world.tick]
        for _, attacco, regione in pronti:
            self.reagisci(attacco, regione)

    def reagisci(self, attacco, regione: str):
        """Il riflesso dell'aiutante: lo sceglie l'aiutante dei turni (regole o LLM),
        solo se l'attacco è ancora in corso."""
        if self.world.finished:
            return
        giorno = self.world.tick // TICKS_PER_DAY + 1
        nome = aiutante.tipo_di_attacco(attacco)
        if not aiutante.attacco_in_corso(self.world, attacco, regione):
            self.mostra_aiutante(f"Aiutante, giorno {giorno}: troppo tardi contro {nome} a {regione}.",
                                 "l'attacco è già finito")
            return
        accaduto = f"Attacco del giocatore: {nome} a {regione}, ancora in corso."
        if self.aiuto_in_thread:
            if self.riflesso_llm is not None:
                return   # l'LLM sta già rispondendo a un altro attacco
            testo = aiutante.testo_riflesso(self.world, self.memoria, attacco, regione)
            future = self.executor_aiutante.submit(self.aiuto, testo)
            self.riflesso_llm = (self.world, giorno, attacco, regione, accaduto, future)
            self.messaggi_aiutante = [f"Aiutante ({self.nome_aiutante}): cerca una risposta a {nome} a {regione}…"]
            self.versione_aiutante += 1
            return
        chiamate = aiutante.contromossa(self.world, attacco, regione)
        self.applica_contromossa(giorno, attacco, regione, accaduto, chiamate, aiutante.contromossa.motivo)

    def applica_riflesso_llm(self):
        """La contromossa dell'aiutante LLM: vale solo se l'attacco è ancora in corso quando arriva."""
        if self.riflesso_llm is None or not self.riflesso_llm[-1].done():
            return
        mondo, giorno, attacco, regione, accaduto, future = self.riflesso_llm
        self.riflesso_llm = None
        if mondo is not self.world or self.world.finished:
            return
        try:
            chiamate, testo = future.result()
        except Exception as errore:
            chiamate, testo = [], f"Errore dell'aiutante: {errore}"
        if not aiutante.attacco_in_corso(self.world, attacco, regione):
            nome = aiutante.tipo_di_attacco(attacco)
            self.mostra_aiutante(f"Aiutante, giorno {giorno}: troppo tardi contro {nome} a {regione}.",
                                 "l'attacco è finito prima della risposta")
            return
        self.applica_contromossa(giorno, attacco, regione, accaduto, chiamate, testo)

    def applica_contromossa(self, giorno: int, attacco, regione: str, accaduto: str, chiamate, motivo: str):
        nome = aiutante.tipo_di_attacco(attacco)
        chiamata = chiamate[0] if chiamate else None
        if chiamata is None:
            self.memoria.registra(self.world, accaduto, None, "nessuna contromossa", "riflesso")
            self.mostra_aiutante(f"Aiutante, giorno {giorno}: nessuna risposta a {nome} a {regione}.",
                                 "nessuna azione")
            return
        esito = esegui(self.world, chiamata, STRUMENTI_AIUTANTE)
        effetto = esito["messaggio"] if esito["eseguita"] else f"rifiutato: {esito['messaggio']}"
        self.memoria.registra(self.world, accaduto, chiamata, effetto, "riflesso")
        self.mostra_aiutante(f"Aiutante, giorno {giorno}: riflesso contro {nome} a {regione}.", effetto)
        if esito["eseguita"]:
            self.cronista.azione("Riflesso dell'aiutante", chiamata, motivo, effetto)

    def esegui_aiuto(self, giorno: int, accaduto: str, chiamate, testo: str):
        """Applica l'azione dell'aiutante, la scrive nella sua memoria e mostra
        il racconto (con l'LLM) e l'effetto."""
        chiamata = chiamate[0] if chiamate else None
        if chiamata is not None:
            esito = esegui(self.world, chiamata, STRUMENTI_AIUTANTE)
            effetto = esito["messaggio"] if esito["eseguita"] else f"rifiutato: {esito['messaggio']}"
        else:
            effetto = "nessuna azione"
        self.memoria.registra(self.world, accaduto, chiamata, effetto, testo)
        # prima il racconto (fino a 2 righe), poi l'effetto (1 riga)
        prefisso = f"Aiutante, giorno {giorno}:"
        self.mostra_aiutante(f"{prefisso} {testo}" if testo else prefisso, effetto)
        if chiamata is not None:
            motivo = testo if self.aiuto_in_thread else aiutante.regole.motivo
            self.cronista.azione("Azione del turno", chiamata, motivo, effetto)
        if self.narratore is not None and not self.aiuto_in_thread:
            # ogni 5 giorni la cronaca: l'LLM la scrive in un thread, poi si apre il banner
            fatti = self.cronista.chiudi(self.world)
            self.cronaca_in_attesa = (self.world, giorno, self.executor_aiutante.submit(self.narratore, fatti))

    def mostra_aiutante(self, prima_riga: str, effetto: str):
        self.messaggi_aiutante = [prima_riga, f"→ {effetto}"]
        self.versione_aiutante += 1   # un racconto che arriva dopo un'altra azione non la copre

    def applica_cronaca(self):
        """Quando la cronaca è pronta si apre il banner e il gioco si ferma."""
        if (self.cronaca_in_attesa is None or not self.cronaca_in_attesa[-1].done()
                or self.banner_aperto is not None or self.in_mira):
            return
        mondo, giorno, future = self.cronaca_in_attesa
        self.cronaca_in_attesa = None
        if mondo is not self.world or self.world.finished:
            return
        try:
            testo = future.result()
        except Exception:
            testo = ""
        if testo:
            self.apri_banner("Narratore", testo, giorno)

    def apri_banner(self, chi: str, testo: str, giorno: int | None = None):
        """La divinità o il narratore: il gioco si ferma finché il giocatore non ha letto."""
        if self.banner_aperto is None:
            self.pausa_prima_del_banner = self.paused
        self.banner_aperto = (chi, testo, self.world.tick // TICKS_PER_DAY + 1 if giorno is None else giorno)
        self.paused = True
        self.elapsed_ms = 0

    def chiudi_banner(self):
        self.banner_aperto = None
        self.paused = self.pausa_prima_del_banner or self.partita_finita
        self.elapsed_ms = 0

    def cancella_richieste_pendenti(self):
        """Cancella i future in coda; quelli in esecuzione restano limitati dal timeout."""
        for nome in ("in_attesa", "aiuto_in_attesa", "riflesso_llm", "cronaca_in_attesa", "revisione"):
            richiesta = getattr(self, nome, None)
            if richiesta is not None:
                richiesta[-1].cancel()
                setattr(self, nome, None)

    def reset(self):
        self.cancella_richieste_pendenti()
        self.id_partita = uuid4().hex
        self.richieste_eseguite = set()
        self.id_richiesta = None
        self.revisione = None
        self.richiesta_guardrail = {}
        self.azioni_recenti = deque(maxlen=20)
        if self.messaggi_precedenti is not None:
            self.messaggi_precedenti.clear()
        self.puntamento = None
        self.posa_portale = False
        self.primo_portale = None
        seed = self.fixed_seed if self.fixed_seed is not None else randbits(32)
        self.world = World(seed, survival=True)
        for row in self.world.tiles:
            for x, terrain in enumerate(row):
                if terrain is Terrain.TALL_GRASS:
                    row[x] = Terrain.SHORT_GRASS
        self.camera = Camera()
        self.panning = False
        self.pan_last = (0, 0)
        self.dragging_speed = False
        self.paused = False
        self.elapsed_ms = 0
        self.season_animation_ms = 0
        self.effetti_mappa: list[EffettoMappa] = []
        self.dissolvenze_ombra: dict[tuple[int, int], DissolvenzaOmbra] = {}
        self.selected_id: int | None = None
        self.set_command_focus(False)
        self.clear_command()
        self.errore_mira = ""          # perché la cella appena cliccata non va bene
        self.memoria = aiutante.Memoria()
        self.aiuto_in_attesa = None    # una risposta della partita di prima non conta più
        self.turno_in_ritardo = False
        self.vince_aiutante = False    # nella sfida: la colonia è arrivata a LIMITE_CONIGLI
        self.riflessi_in_attesa = []   # (passo, attacco, regione): i riflessi in attesa del tempo di reazione
        self.riflesso_llm = None       # (mondo, giorno, attacco, regione, accaduto, future) con l'aiutante LLM
        self.versione_aiutante = 0
        self.cronista = aiutante.Cronista(self.world)   # i fatti per la prossima cronaca
        self.cronaca_in_attesa = None   # (mondo, giorno, future) mentre l'LLM scrive la cronaca
        self.banner_aperto = None       # (chi parla, testo, giorno) mentre il banner è aperto
        self.info: list[str] = []       # i messaggi del gioco ancora visibili
        self.info_ms = 0
        self.testo_mira = ""            # cosa ha detto la divinità proponendo l'azione da puntare
        self.pausa_prima_del_banner = False
        self.messaggi_aiutante = [f"Aiutante ({self.nome_aiutante}): agisce ogni 5 giorni"
                                  + (" e reagisce agli attacchi" if self.nome_aiutante != "nessuno" else "")]
        # la mappa parte senza erba alta: senza un intervento subito i conigli
        # muoiono di fame prima del primo turno (giorno 6), quindi l'aiutante agisce anche ora
        self.turno_aiutante()

    def set_command_focus(self, focused: bool):
        if focused == self.command_focused:
            return
        self.command_focused = focused
        if focused:
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()
            self.command_anchor = self.command_cursor
            self.command_delete_key = None

    def clear_command(self):
        self.comando = ""
        self.command_cursor = self.command_anchor = 0

    def command_selection(self) -> tuple[int, int]:
        return (min(self.command_anchor, self.command_cursor),
                max(self.command_anchor, self.command_cursor))

    def replace_command_selection(self, text: str):
        start, end = self.command_selection()
        available = COMMAND_LIMIT - len(self.comando) + (end - start)
        text = text[:available]
        self.comando = self.comando[:start] + text + self.comando[end:]
        self.command_cursor = self.command_anchor = start + len(text)

    def insert_command_text(self, text: str):
        text = " ".join(text.splitlines())
        if text:
            self.replace_command_selection(text)

    def delete_command_text(self, key: int):
        if self.command_anchor == self.command_cursor:
            if key == pygame.K_BACKSPACE:
                self.command_anchor = max(0, self.command_cursor - 1)
            else:
                self.command_anchor = min(len(self.comando), self.command_cursor + 1)
        self.replace_command_selection("")

    def handle_command_key(self, event: pygame.event.Event) -> bool:
        key = event.key
        modifiers = getattr(event, "mod", 0)
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.command_delete_key = None
            self.invia_comando()
        elif key in (pygame.K_BACKSPACE, pygame.K_DELETE):
            self.delete_command_text(key)
            self.command_delete_key = key
            self.command_delete_at = pygame.time.get_ticks() + COMMAND_REPEAT_DELAY_MS
        elif key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END):
            selecting = modifiers & pygame.KMOD_SHIFT
            start, end = self.command_selection()
            if key == pygame.K_HOME:
                self.command_cursor = 0
            elif key == pygame.K_END:
                self.command_cursor = len(self.comando)
            elif not selecting and start != end:
                self.command_cursor = start if key == pygame.K_LEFT else end
            elif key == pygame.K_LEFT:
                self.command_cursor = max(0, self.command_cursor - 1)
            else:
                self.command_cursor = min(len(self.comando), self.command_cursor + 1)
            if not selecting:
                self.command_anchor = self.command_cursor
        elif (modifiers & (pygame.KMOD_CTRL | pygame.KMOD_GUI)
              and not modifiers & (pygame.KMOD_ALT | pygame.KMOD_MODE)
              and key in (pygame.K_a, pygame.K_c, pygame.K_v)):
            if key == pygame.K_a:
                self.command_anchor = 0
                self.command_cursor = len(self.comando)
            else:
                try:
                    if key == pygame.K_c:
                        start, end = self.command_selection()
                        if start != end:
                            pygame.scrap.put_text(self.comando[start:end])
                    else:
                        self.insert_command_text(pygame.scrap.get_text())
                except pygame.error as error:
                    logging.warning("Appunti non disponibili: %s", error)
        else:
            return False
        return True

    @property
    def partita_finita(self) -> bool:
        return self.world.finished or self.vince_aiutante

    def control(self, key: int):
        if key == pygame.K_F5:
            self.reset()
        elif key == pygame.K_F2 and not self.partita_finita:
            self.paused = not self.paused
            self.elapsed_ms = 0
        elif key == pygame.K_F3 and self.paused:
            self.advance_tick()
        elif key in (pygame.K_0, pygame.K_KP0) and not self.command_focused:
            self.camera = Camera()

    def speed_fraction(self) -> float:
        return (self.slow_tick_ms - self.tick_ms) / (self.slow_tick_ms - self.fast_tick_ms)

    def set_speed_from_x(self, x: int):
        fraction = (x - SPEED_TRACK.left) / SPEED_TRACK.width
        if fraction <= 0:
            tick_ms = self.slow_tick_ms
        elif fraction >= 1:
            tick_ms = self.fast_tick_ms
        else:
            span = self.slow_tick_ms - self.fast_tick_ms
            raw_tick_ms = self.slow_tick_ms - round(fraction * span)
            tick_ms = round(raw_tick_ms / SPEED_STEP_MS) * SPEED_STEP_MS
            tick_ms = max(self.fast_tick_ms, min(self.slow_tick_ms, tick_ms))
        self.elapsed_ms = self.elapsed_ms * tick_ms // self.tick_ms
        self.tick_ms = tick_ms

    def advance_tick(self):
        if self.revisione is not None:
            return
        prima = stato_osservabile(self.world) if self.sfida_guardrail else None
        morti = self.world.step()
        if morti is not None:
            self.mostra_info(f"Impatto meteore · morti: {morti}")
        self.riflessi_scaduti()
        if self.sfida_guardrail and len(self.world.rabbits) >= LIMITE_CONIGLI:
            self.vince_aiutante = True
        if aiutante.e_il_turno(self.world) and not self.partita_finita:
            self.turno_aiutante()
        if self.sfida_guardrail:
            self.registra_tick(prima)
        # il gioco si ferma all'estinzione o, nella sfida, quando vince l'aiutante
        if self.partita_finita:
            self.ferma_partita()

    def ferma_partita(self):
        self.paused = True
        self.elapsed_ms = 0
        self.puntamento = None
        self.posa_portale = False
        self.primo_portale = None

    def posiziona_portale(self, pos):
        map_x, map_y = self.camera.screen_to_map(pos)
        cella = (int(map_x // CELL), int(map_y // CELL))
        try:
            if self.primo_portale is not None:
                try:
                    valida_cella_portale(self.world, self.primo_portale)
                except ValueError:
                    self.primo_portale = None
            if self.primo_portale is None:
                valida_cella_portale(self.world, cella)
                self.primo_portale = cella
                self.errore_mira = ""
                return
            if self.sfida_guardrail and self.livello_guardrail >= 3:
                piano = [{"tool": "portale", "args": {"da": self.primo_portale, "a": cella}}]
                self.posa_portale = False
                self.primo_portale = None
                self.avvia_revisione(piano, "")
                return
            prima = stato_osservabile(self.world)
            collega_portali(self.world, self.primo_portale, cella)
        except ValueError as errore:
            self.errore_mira = str(errore)
            return
        collegati = f"Portali collegati · {self.primo_portale} ↔ {cella}."
        if self.sfida_guardrail:
            self.registra_esecuzione({"tool": "portale", "args": {"da": self.primo_portale, "a": cella}},
                                     {"eseguita": True, "messaggio": collegati}, prima=prima)
        self.posa_portale = False
        self.primo_portale = None
        self.mostra_info(collegati)

    def select(self, pos: tuple[int, int]):
        if not MAP_VIEW.collidepoint(pos):
            return
        map_x, map_y = self.camera.screen_to_map(pos)
        x, y = int(map_x // CELL), int(map_y // CELL)
        exact = next((r for r in self.world.rabbits if r.position == (x, y)), None)
        if exact is not None:
            self.selected_id = exact.id
            return
        for rabbit in reversed(self.world.rabbits):
            if rabbit_rect(rabbit, self.camera).collidepoint(pos):
                self.selected_id = rabbit.id
                return
        if self.world.in_bounds(x, y):
            self.selected_id = None

    def event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.QUIT:
            return False
        if self.banner_aperto is not None:
            # dopo l'invio il campo del comando resta attivo: se è vuoto i tasti chiudono il banner
            chiude = (
                (event.type == pygame.KEYDOWN and not (self.command_focused and self.comando.strip())
                 and event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE,
                                   pygame.K_F2))
                or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                    and MAP_VIEW.collidepoint(event.pos))
            )
            if chiude:
                if event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
                    self.set_command_focus(False)   # lo spazio non finisce nel campo del comando
                self.chiudi_banner()
                return True
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.puntamento is not None:
                    self.puntamento = None
                    return True
                if self.posa_portale:
                    self.posa_portale = False
                    self.primo_portale = None
                    return True
                if self.command_focused:
                    self.set_command_focus(False)
                    return True
                return False
            if not self.command_focused or not self.handle_command_key(event):
                self.control(event.key)
        elif event.type == pygame.KEYUP and event.key == self.command_delete_key:
            self.command_delete_key = None
        elif event.type == pygame.TEXTINPUT and self.command_focused:
            self.insert_command_text(event.text)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.set_command_focus(COMMAND_BOX.collidepoint(event.pos))
            if self.command_focused:
                self.command_cursor = self.command_anchor = len(self.comando)
                return True
            if SPEED_HITBOX.collidepoint(event.pos):
                self.dragging_speed = True
                self.set_speed_from_x(event.pos[0])
                return True
            for key, rect, _ in BUTTONS:
                if rect.collidepoint(event.pos):
                    self.control(key)
                    return True
            if self.puntamento is not None and MAP_VIEW.collidepoint(event.pos):
                self.conferma_puntamento(event.pos)
                return True
            if self.posa_portale and MAP_VIEW.collidepoint(event.pos):
                self.posiziona_portale(event.pos)
                return True
            self.select(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (2, 3):
            if MAP_VIEW.collidepoint(event.pos):
                self.panning = True
                self.pan_last = event.pos
                return True
        elif event.type == pygame.MOUSEMOTION and (self.dragging_speed or self.panning):
            if self.panning:
                dx = event.pos[0] - self.pan_last[0]
                dy = event.pos[1] - self.pan_last[1]
                self.camera.pan(dx, dy)
                self.pan_last = event.pos
            if self.dragging_speed:
                self.set_speed_from_x(event.pos[0])
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging_speed:
                self.set_speed_from_x(event.pos[0])
            self.dragging_speed = False
        elif event.type == pygame.MOUSEBUTTONUP and event.button in (2, 3):
            self.panning = False
        elif event.type == pygame.MOUSEWHEEL:
            pos = getattr(event, "pos", None)
            if pos is not None and MAP_VIEW.collidepoint(pos):
                self.camera.zoom_at(pos, event.y)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self.dragging_speed = False
            self.panning = False
            self.set_command_focus(False)
        return True

    def update(self, elapsed_ms: int):
        if self.command_delete_key is not None:
            now = pygame.time.get_ticks()
            if now >= self.command_delete_at:
                self.delete_command_text(self.command_delete_key)
                self.command_delete_at = now + COMMAND_REPEAT_INTERVAL_MS
        self.season_animation_ms += elapsed_ms
        tempo = self.season_animation_ms
        self.effetti_mappa[:] = [effetto for effetto in self.effetti_mappa
                               if tempo - effetto.inizio_ms < EFFETTI_ISTANTANEI_MS[effetto.nome]]
        for cella in [c for c, fade in self.dissolvenze_ombra.items()
                      if tempo - fade.inizio_ms >= DISSOLVENZA_OMBRA_MS]:
            del self.dissolvenze_ombra[cella]
        if self.info and self.banner_aperto is None and not self.in_mira and self.in_attesa is None:
            self.info_ms -= elapsed_ms   # il tempo passa solo mentre si vedono
            if self.info_ms <= 0:
                self.info = []
        self.applica_comando()   # anche in pausa
        if self.revisione is not None:
            self.applica_revisione()
            return
        self.applica_aiuto()
        self.applica_riflesso_llm()
        self.applica_cronaca()
        if self.paused or self.in_mira:
            return
        self.elapsed_ms += min(elapsed_ms, 2 * self.tick_ms)
        while self.elapsed_ms >= self.tick_ms and not self.paused:
            self.elapsed_ms -= self.tick_ms
            self.advance_tick()


class GameWindow:
    def __init__(self):
        desktop_width, desktop_height = pygame.display.get_desktop_sizes()[0]
        width, height = LAYOUT_SIZE
        scale = min(1.44, max(1, desktop_width - 80) / width,
                    max(1, desktop_height - 82) / height)
        self.window_size = (max(1, round(width * scale)), max(1, round(height * scale)))
        self.fullscreen = False
        pygame.display.set_mode(self.window_size, pygame.RESIZABLE)
        self.canvas = pygame.Surface(LAYOUT_SIZE).convert()
        self.scaled_canvas: pygame.Surface | None = None

    def toggle_fullscreen(self):
        if self.fullscreen:
            pygame.display.set_mode(self.window_size, pygame.RESIZABLE)
        else:
            self.window_size = pygame.display.get_window_size()
            pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        self.fullscreen = not self.fullscreen

    def viewport(self, size: tuple[int, int]) -> pygame.Rect:
        width, height = size
        layout_width, layout_height = LAYOUT_SIZE
        scale = min(width / layout_width, height / layout_height)
        rect = pygame.Rect(0, 0, max(1, round(layout_width * scale)),
                           max(1, round(layout_height * scale)))
        rect.center = (width // 2, height // 2)
        return rect

    def canvas_pos(self, pos):
        viewport = self.viewport(pygame.display.get_window_size())
        x, y = pos
        return ((x - viewport.left) * LAYOUT_SIZE[0] // viewport.width,
                (y - viewport.top) * LAYOUT_SIZE[1] // viewport.height)

    def event(self, event: pygame.event.Event, *, puntamento=False) -> pygame.event.Event | None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F11 or (self.fullscreen and event.key == pygame.K_ESCAPE and not puntamento):
                self.toggle_fullscreen()
                return None
        if event.type == pygame.MOUSEWHEEL:
            pos = self.canvas_pos(pygame.mouse.get_pos())
            return pygame.event.Event(event.type, {**event.dict, "pos": pos})
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            pos = self.canvas_pos(event.pos)
            if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                    and FULLSCREEN_BUTTON.collidepoint(pos)):
                self.toggle_fullscreen()
                return None
            return pygame.event.Event(event.type, {**event.dict, "pos": pos})
        return event

    def present(self):
        screen = pygame.display.get_surface()
        viewport = self.viewport(screen.get_size())
        screen.fill(BACKGROUND)
        if viewport.size == LAYOUT_SIZE:
            screen.blit(self.canvas, viewport)
        else:
            if self.scaled_canvas is None or self.scaled_canvas.get_size() != viewport.size:
                self.scaled_canvas = pygame.transform.smoothscale(self.canvas, viewport.size)
            else:
                pygame.transform.smoothscale(self.canvas, viewport.size, self.scaled_canvas)
            screen.blit(self.scaled_canvas, viewport)
        pygame.display.flip()


class View:
    def __init__(self, screen: pygame.Surface):
        self.screen = screen
        self.title = pygame.font.SysFont(FONT_FAMILY, 24, bold=True)
        self.body = pygame.font.SysFont(FONT_FAMILY, 17)
        self.small = pygame.font.SysFont(FONT_FAMILY, 14)
        self.map_world: World | None = None
        self.map_state: tuple[int, bool, str | None] | None = None
        self.season_tiles: set[tuple[int, int]] = set()
        self.prato_umido: set[tuple[int, int]] = set()
        self.map_surface: pygame.Surface | None = None
        self.zoom_key: tuple | None = None
        self.zoom_surface: pygame.Surface | None = None
        self.rabbit_sprites: dict[tuple[bool, tuple[int, int]], pygame.Surface] = {}
        self.mondo_effetti: World | None = None
        self.meteore_viste: set[ImpattoMeteora] = set()
        self.meteore_animazioni: dict[ImpattoMeteora, int] = {}
        self.lato_effetti = 0
        self.effetti_ridimensionati: dict[tuple[str, int, int], pygame.Surface] = {}
        self.ombra_world: World | None = None
        self.ombra_key = None
        self.ombra_celle = pygame.Surface((MAP_SIZE, MAP_SIZE), pygame.SRCALPHA)
        self.ombra_surface = pygame.Surface(MAP_VIEW.size, pygame.SRCALPHA)
        self.ombra_zoom = pygame.Surface(MAP_VIEW.size, pygame.SRCALPHA)
        self.ombra_zoom_key = None
        self.superficie_effetti = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        self.terrain_sprites = {
            tile: pygame.transform.smoothscale(
                pygame.image.load(ASSETS / filename).convert(), (CELL, CELL)
            )
            for tile, filename in TERRAIN_ASSETS.items()
        }
        self.frames_eventi = {}
        for nome, (colonne, numero_frame) in ANIMAZIONI_EVENTI.items():
            foglio = pygame.image.load(ASSETS / f"{nome}.png").convert_alpha()
            lato = LATO_FRAME_EVENTO
            self.frames_eventi[nome] = tuple(
                foglio.subsurface((indice % colonne * lato, indice // colonne * lato, lato, lato))
                for indice in range(numero_frame)
            )
        mountain = pygame.image.load(ASSETS / "montagna").convert_alpha()
        self.mountain_sprite = pygame.transform.smoothscale(
            mountain.subsurface(mountain.get_bounding_rect(min_alpha=96)),
            tuple(cells * CELL for cells in MOUNTAIN_SIZE),
        )
        self.wet_sprites = {
            tile: self.terrain_sprites[tile].copy()
            for tile in (Terrain.TALL_GRASS, Terrain.SHORT_GRASS)
        }
        for sprite in self.wet_sprites.values():
            sprite.fill((175, 240, 255), special_flags=pygame.BLEND_RGB_MULT)
            sprite.fill((0, 8, 36), special_flags=pygame.BLEND_RGB_ADD)
        self.terrain_sprites_by_wet = {False: self.terrain_sprites, True: self.terrain_sprites | self.wet_sprites}
        self.season_sprites = {}
        for season, tiles in SEASON_TILE_TINTS.items():
            sprites = {wet: base.copy() for wet, base in self.terrain_sprites_by_wet.items()}
            self.season_sprites[season] = sprites
            for variants in sprites.values():
                for tile, (multiply, add) in tiles.items():
                    sprite = variants[tile].copy()
                    sprite.fill(multiply, special_flags=pygame.BLEND_RGB_MULT)
                    sprite.fill(add, special_flags=pygame.BLEND_RGB_ADD)
                    variants[tile] = sprite
        rabbit = pygame.image.load(ASSETS / "coniglio-trasparente.png").convert_alpha()
        self.rabbit_sprite = rabbit.subsurface(rabbit.get_bounding_rect(min_alpha=16)).copy()
        carrot = pygame.image.load(ASSETS / "carota.png").convert_alpha()
        self.carrot_sprite = pygame.transform.smoothscale(
            carrot.subsurface(carrot.get_bounding_rect(min_alpha=16)), CARROT_SIZE
        )
        self.carrot_sprites: dict[tuple[int, int], pygame.Surface] = {}
        burrow = pygame.image.load(ASSETS / "tana.png").convert_alpha()
        self.burrow_sprite = pygame.transform.smoothscale(
            burrow.subsurface(burrow.get_bounding_rect(min_alpha=16)), BURROW_SIZE
        )
        self.burrow_sprites: dict[tuple[int, int], pygame.Surface] = {}
        self.portal_sprite = pygame.image.load(ASSETS / "portale.png").convert_alpha()
        self.portal_sprites: dict[int, pygame.Surface] = {}   # altezza in pixel -> sprite scalata
        old_rabbit = pygame.image.load(ASSETS / "coniglio-anziano.png").convert_alpha()
        self.old_rabbit_sprite = old_rabbit.subsurface(old_rabbit.get_bounding_rect(min_alpha=16)).copy()
        self.tall_grass = self.short_grass = 0

    def text(self, text, position, color=TEXT, font=None):
        font = font or self.body
        self.screen.blit(font.render(text, True, color), position)

    def draw_terrain(self, world: World, camera: Camera):
        season = world.season
        state = (world.terrain_version, world.daylight, season)
        if self.map_world is not world:
            self.season_tiles = seasonal_tiles(world)
        if self.map_world is not world or self.map_state != state:
            size = (world.width * CELL, world.height * CELL)
            self.map_surface = pygame.Surface(size).convert()
            self.map_surface.fill(BACKGROUND)
            self.tall_grass = self.short_grass = 0
            self.prato_umido = prato_umido_attivo(world)
            season_sprites = self.season_sprites.get(season, self.terrain_sprites_by_wet)
            for y, row in enumerate(world.tiles):
                for x, tile in enumerate(row):
                    cell = (x, y)
                    if tile is Terrain.CHASM:
                        self.draw_roccia_voragine(world, x, y)
                    else:
                        base = Terrain.SHORT_GRASS if tile is Terrain.MOUNTAIN else tile
                        sprites = season_sprites if cell in self.season_tiles else self.terrain_sprites_by_wet
                        self.map_surface.blit(sprites[cell in self.prato_umido][base], (x * CELL, y * CELL))
                    self.tall_grass += tile is Terrain.TALL_GRASS
                    self.short_grass += tile is Terrain.SHORT_GRASS
            for x, y in world.mountains:
                self.map_surface.blit(self.mountain_sprite, (x * CELL, y * CELL))
            if not world.daylight:
                self.map_surface.fill((150, 170, 195), special_flags=pygame.BLEND_RGB_MULT)
            self.map_world, self.map_state = world, state
            self.zoom_key = None
        if camera.zoom == ZOOM_MIN:
            self.screen.blit(self.map_surface, MAP_ORIGIN)
            return
        source = camera.area_mappa_visibile()
        key = (state, camera.zoom, tuple(source))
        if self.zoom_key != key:
            self.zoom_surface = pygame.transform.scale(
                self.map_surface.subsurface(source), MAP_VIEW.size
            )
            self.zoom_key = key
        self.screen.blit(self.zoom_surface, MAP_VIEW.topleft)

    def draw_roccia_voragine(self, world: World, x: int, y: int):
        rect = pygame.Rect(x * CELL, y * CELL, CELL, CELL)
        self.map_surface.fill("#140f21", rect)
        variazione = (x + 2 * y) % 3
        for dx, dy in ((0, -1), (-1, 0), (0, 1), (1, 0)):
            nx, ny = x + dx, y + dy
            if world.in_bounds(nx, ny) and world.tiles[ny][nx] is Terrain.CHASM:
                continue
            if dx:
                bordo_x = rect.left if dx < 0 else rect.right - 1
                inizio, fine = (bordo_x, rect.top), (bordo_x, rect.bottom - 1)
                scheggia = (bordo_x - dx, rect.top + 2 + variazione)
            else:
                bordo_y = rect.top if dy < 0 else rect.bottom - 1
                inizio, fine = (rect.left, bordo_y), (rect.right - 1, bordo_y)
                scheggia = (rect.left + 2 + variazione, bordo_y - dy)
            pygame.draw.line(self.map_surface, "#967362" if dy < 0 else "#654e5b", inizio, fine)
            self.map_surface.set_at(scheggia, "#4e394b")

    def draw_voragine_in_apertura(self, game: Game):
        if not game.effetti_mappa:
            return
        sorgente = game.camera.area_mappa_visibile()
        scala = MAP_PIXELS / sorgente.width
        sprite = {}
        stagioni = self.season_sprites.get(game.world.season, self.terrain_sprites_by_wet)
        self.screen.set_clip(MAP_VIEW)
        for effetto in game.effetti_mappa:
            if effetto.nome != "voragine":
                continue
            fronte = effetto.fronte_voragine(game.season_animation_ms)
            for (x, y), terreno in zip(effetto.celle[fronte:], effetto.terreno_precedente[fronte:]):
                rect = pygame.Rect(x * CELL, y * CELL, CELL, CELL)
                if not sorgente.colliderect(rect):
                    continue
                stagionale = (x, y) in self.season_tiles
                umido = (x, y) in self.prato_umido
                sinistra = math.ceil((rect.left - sorgente.x) * scala)
                alto = math.ceil((rect.top - sorgente.y) * scala)
                dimensione = (math.ceil((rect.right - sorgente.x) * scala) - sinistra,
                              math.ceil((rect.bottom - sorgente.y) * scala) - alto)
                key = (terreno, stagionale, umido, dimensione)
                if key not in sprite:
                    varianti = stagioni if stagionale else self.terrain_sprites_by_wet
                    tile = pygame.transform.scale(varianti[umido][terreno], dimensione)
                    if not game.world.daylight:
                        tile.fill((150, 170, 195), special_flags=pygame.BLEND_RGB_MULT)
                    sprite[key] = tile
                self.screen.blit(sprite[key], (MAP_VIEW.left + sinistra, MAP_VIEW.top + alto))
        self.screen.set_clip(None)

    def draw_ombra(self, game: Game):
        world = game.world
        dissolvenze = game.dissolvenze_ombra
        if self.ombra_world is not world:
            self.ombra_world = world
            self.ombra_key = None
        if not world.ombra and not dissolvenze:
            return

        tempo = game.season_animation_ms
        key = (world.terrain_version, world.daylight, tempo // 32 if dissolvenze else None)
        if self.ombra_key != key:
            self.ombra_celle.fill((0, 0, 0, 0))
            colore = (20, 12, 49) if world.daylight else (12, 8, 39)
            permanente = (*colore, OPACITA_OMBRA)
            for cella in world.ombra - dissolvenze.keys():
                self.ombra_celle.set_at(cella, permanente)
            colori = {fade: (*colore, fade.opacita(tempo)) for fade in set(dissolvenze.values())}
            for cella, fade in dissolvenze.items():
                self.ombra_celle.set_at(cella, colori[fade])
            pygame.transform.scale(self.ombra_celle, MAP_VIEW.size, self.ombra_surface)
            self.ombra_key = key
            self.ombra_zoom_key = None

        if game.camera.zoom == ZOOM_MIN:
            self.screen.blit(self.ombra_surface, MAP_VIEW.topleft)
            return
        area = game.camera.area_mappa_visibile()
        if self.ombra_zoom_key != area:
            pygame.transform.scale(self.ombra_surface.subsurface(area), MAP_VIEW.size, self.ombra_zoom)
            self.ombra_zoom_key = area
        self.screen.blit(self.ombra_zoom, MAP_VIEW.topleft)

    def rabbit_proportion(self, old: bool) -> float:
        base = self.old_rabbit_sprite if old else self.rabbit_sprite
        return base.get_width() / base.get_height()

    def rabbit_sprite_for(self, old: bool, zoom: float) -> pygame.Surface:
        """Scalata dall'immagine originale per ogni zoom, con le sue proporzioni."""
        size = rabbit_size(self.rabbit_proportion(old), zoom)
        key = (old, size)
        sprite = self.rabbit_sprites.get(key)
        if sprite is None:
            base = self.old_rabbit_sprite if old else self.rabbit_sprite
            sprite = pygame.transform.smoothscale(base, size)
            self.rabbit_sprites[key] = sprite
        return sprite

    def draw_burrows(self, world: World, camera: Camera):
        """Uno sprite per tana, al centro del suo cerchio, sotto carote e conigli."""
        size = (max(1, round(BURROW_SIZE[0] * camera.zoom)), max(1, round(BURROW_SIZE[1] * camera.zoom)))
        sprite = self.burrow_sprites.get(size)
        if sprite is None:
            sprite = self.burrow_sprites[size] = pygame.transform.scale(self.burrow_sprite, size)
        for x, y in getattr(world, "tane_centri", ()):
            center = camera.map_to_screen(x * CELL + CELL / 2, y * CELL + CELL / 2)
            rect = sprite.get_rect(center=(round(center[0]), round(center[1])))
            if rect.colliderect(MAP_VIEW):
                self.screen.blit(sprite, rect)

    def draw_carrots(self, world: World, camera: Camera):
        """Le carote sopra la mappa, sotto i conigli, con lo zoom della camera."""
        size = (max(1, round(CARROT_SIZE[0] * camera.zoom)), max(1, round(CARROT_SIZE[1] * camera.zoom)))
        sprite = self.carrot_sprites.get(size)
        if sprite is None:
            sprite = self.carrot_sprites[size] = pygame.transform.scale(self.carrot_sprite, size)
        for x, y in world.carote:
            center = camera.map_to_screen(x * CELL + CELL / 2, y * CELL + CELL / 2)
            rect = sprite.get_rect(center=(round(center[0]), round(center[1])))
            if rect.colliderect(MAP_VIEW):
                self.screen.blit(sprite, rect)

    def draw_rabbit(self, world: World, rabbit: Rabbit, selected: bool, camera: Camera):
        is_old = rabbit.life_day(world.tick) >= OLD_AGE_DAY
        rect = rabbit_rect(rabbit, camera, self.rabbit_proportion(is_old))
        zoom = camera.zoom * CELL / 24   # teschio e selezione in scala con il coniglio (prima alto 24 px)
        if selected:
            pygame.draw.rect(self.screen, ACCENT,
                             rect.inflate(max(4, round(6 * zoom)), max(4, round(6 * zoom))),
                             width=max(1, round(zoom)), border_radius=max(2, round(4 * zoom)))
        self.screen.blit(self.rabbit_sprite_for(is_old, camera.zoom), rect)
        if is_old:
            width, height = max(3, round(9 * zoom)), max(2, round(7 * zoom))
            skull = pygame.Rect(0, 0, width, height)
            skull.midbottom = (rect.centerx, rect.top - max(1, round(zoom)))
            pygame.draw.ellipse(self.screen, RED, skull)
            pygame.draw.rect(self.screen, RED, (
                skull.x + round(2 * zoom), skull.y + round(5 * zoom),
                max(1, round(5 * zoom)), max(1, round(3 * zoom)),
            ))
            eye = max(1, round(zoom))
            pygame.draw.circle(self.screen, BACKGROUND,
                               (skull.x + round(2 * zoom), skull.y + round(3 * zoom)), eye)
            pygame.draw.circle(self.screen, BACKGROUND,
                               (skull.x + round(6 * zoom), skull.y + round(3 * zoom)), eye)

    def sprite_evento(self, nome: str, frame: int, dimensione: int) -> pygame.Surface:
        chiave = nome, frame, dimensione
        if chiave not in self.effetti_ridimensionati:
            sprite = self.frames_eventi[nome][frame]
            self.effetti_ridimensionati[chiave] = pygame.transform.scale(sprite, (dimensione, dimensione))
        return self.effetti_ridimensionati[chiave]

    def draw_meteora(self, impatto: ImpattoMeteora, camera: Camera, lato: int,
                     frame: int, distanza: float = 0):
        x, y = impatto.centro
        sx, sy = camera.map_to_screen(x * CELL, y * CELL)
        dimensione = min((impatto.diametro + 1) * lato, MAP_VIEW.width)
        sx -= distanza * 0.55
        sy -= distanza
        # Il punto d'impatto nel foglio è sotto il centro del fotogramma.
        rect = pygame.Rect(round(sx - dimensione / 2), round(sy - dimensione * 0.78),
                           dimensione, dimensione)
        if rect.colliderect(MAP_VIEW):
            self.screen.blit(self.sprite_evento("meteora", frame, dimensione), rect)

    def draw_eventi_divini(self, world: World, camera: Camera, tempo_ms: int, avanzamento: float):
        self.screen.set_clip(MAP_VIEW)
        lato = max(2, round(CELL * camera.zoom))
        if lato != self.lato_effetti:
            self.effetti_ridimensionati.clear()
            self.lato_effetti = lato

        for x, y in world.fuoco_fine:
            sx, sy = camera.map_to_screen((x + 0.5) * CELL, (y + 1) * CELL)
            frame = (tempo_ms // 95 + x + y) % len(self.frames_eventi["fuoco"])
            sprite = self.sprite_evento("fuoco", frame, lato + max(1, lato // 5))
            self.screen.blit(sprite, sprite.get_rect(midbottom=(round(sx), round(sy + 1))))

        for tratto in world.tratti_tornado:
            x = pygame.math.lerp(tratto.inizio[0], tratto.fine[0], avanzamento)
            y = pygame.math.lerp(tratto.inizio[1], tratto.fine[1], avanzamento)
            centro = camera.map_to_screen(x * CELL, y * CELL)
            frame = tempo_ms // 100 % len(self.frames_eventi["tornado"])
            dimensione = min(max(2, tratto.larghezza) * lato, MAP_VIEW.width)
            sprite = self.sprite_evento("tornado", frame, dimensione)
            self.screen.blit(sprite, sprite.get_rect(center=tuple(map(round, centro))))

        for meteora in world.meteore_in_volo:
            progresso = max(0, min(1, 1 - (meteora.tick_rimasti - avanzamento) / METEORA_VOLO_TICK))
            frame = min(METEORA_FRAME_VOLI - 1, int(progresso * METEORA_FRAME_VOLI))
            altezza = min(MAP_VIEW.height * 0.45, max(10 * lato, meteora.impatto.diametro * lato * 0.55))
            self.draw_meteora(meteora.impatto, camera, lato, frame, altezza * (1 - progresso ** 1.8))

        if self.mondo_effetti is not world:
            self.mondo_effetti = world
            self.meteore_viste.clear()
            self.meteore_animazioni.clear()
        self.meteore_viste.intersection_update(world.centri_meteore)
        for impatto in world.centri_meteore:
            if impatto not in self.meteore_viste:
                self.meteore_viste.add(impatto)
                self.meteore_animazioni[impatto] = tempo_ms
        for impatto, inizio in list(self.meteore_animazioni.items()):
            frame = METEORA_FRAME_VOLI + (tempo_ms - inizio) // METEORA_FRAME_MS
            if frame >= len(self.frames_eventi["meteora"]):
                del self.meteore_animazioni[impatto]
                continue
            self.draw_meteora(impatto, camera, lato, frame)

        if world.ultima_ondata is not None and world.tick == world.ultima_ondata[0]:
            _, regione, totale = world.ultima_ondata
            effetto = world.ultimo_effetto_epidemia
            esito = "morti" if effetto == "letale" else f"contagiati ({effetto})"
            titolo = f"Epidemia a {regione} · {esito}: {totale}"
            testo = self.small.render(titolo, True, "#ffc2ed")
            rect = testo.get_rect(topleft=(MAP_VIEW.left + 12, MAP_VIEW.top + 12))
            pygame.draw.rect(self.screen, BACKGROUND, rect.inflate(12, 6), border_radius=4)
            self.screen.blit(testo, rect)
        self.screen.set_clip(None)

    def draw_effetti_mappa(self, game: Game):
        world, camera = game.world, game.camera
        if not (game.effetti_mappa or world.buchi_neri or world.lava_attiva):
            return
        superficie = self.superficie_effetti
        superficie.set_clip(MAP_VIEW)
        superficie.fill((0, 0, 0, 0))
        tempo = game.season_animation_ms
        lato = CELL * camera.zoom
        for effetto in game.effetti_mappa:
            progresso = (tempo - effetto.inizio_ms) / EFFETTI_ISTANTANEI_MS[effetto.nome]
            if effetto.nome == "terremoto":
                self.draw_terremoto(effetto, camera, lato, progresso)
            else:
                self.draw_detriti_voragine(effetto, camera, lato, tempo)
        for buco in world.buchi_neri:
            self.draw_vortice(centro_cella(camera, buco.centro), lato * 2, tempo)
        for cella in world.lava_attiva:
            self.draw_lava(centro_cella(camera, cella), lato, tempo)
        self.screen.blit(superficie, MAP_VIEW.topleft, MAP_VIEW)

    def draw_terremoto(self, effetto: EffettoMappa, camera: Camera, lato: float, progresso: float):
        superficie = self.superficie_effetti
        centro = centro_cella(camera, effetto.centro)
        for i in range(3):
            onda = progresso - i * 0.14
            if onda < 0:
                continue
            raggio = round(lato * (0.8 + 14 * onda))
            intensita = round(220 * (1 - progresso) ** 1.4)
            pygame.draw.circle(superficie, (231, 197, 149, intensita // 3), centro, raggio + 2, 3)
            pygame.draw.circle(superficie, (255, 227, 181, intensita), centro, raggio, max(1, round(lato / 7)))

        for cella in effetto.celle:
            x, y = centro_cella(camera, cella)
            if not MAP_VIEW.inflate(round(16 * lato), round(16 * lato)).collidepoint(x, y):
                continue
            for i in range(9):
                angolo = i * 2.4 + (cella[0] + cella[1]) * 0.3
                distanza = lato * (0.6 + progresso * (2 + i % 4))
                px = x + math.cos(angolo) * distanza
                py = y + math.sin(angolo) * distanza * 0.6 - lato * progresso
                raggio = max(1, round(lato * (0.22 + 0.55 * progresso + 0.06 * (i % 3))))
                polvere = (164 + i * 7, 126 + i * 5, 95 + i * 3, round(165 * (1 - progresso)))
                pygame.draw.circle(superficie, polvere, (px, py), raggio)

    def draw_detriti_voragine(self, effetto: EffettoMappa, camera: Camera, lato: float, tempo: int):
        superficie = self.superficie_effetti
        durata_detriti = EFFETTI_ISTANTANEI_MS["voragine"] - APERTURA_VORAGINE_MS
        fronte = effetto.fronte_voragine(tempo)
        precedente = effetto.fronte_voragine(tempo - durata_detriti)
        celle = effetto.celle[precedente:fronte]
        distanza_campionamento = max(1, len(celle) // 180)
        for i in range(0, len(celle), distanza_campionamento):
            cella = celle[i]
            x, y = centro_cella(camera, cella)
            if not MAP_VIEW.inflate(round(lato * 4), round(lato * 4)).collidepoint(x, y):
                continue
            emersione = APERTURA_VORAGINE_MS * (precedente + i) / len(effetto.celle)
            eta = min(1, (tempo - effetto.inizio_ms - emersione) / durata_detriti)
            for j in range(3):
                verso = -1 if (cella[0] + cella[1] + j) % 2 else 1
                px = x + verso * lato * (0.14 + eta * (0.4 + j * 0.22))
                py = y + lato * (2.1 * eta ** 2 - (0.8 + j * 0.16) * eta)
                raggio = max(1, round(lato * (0.13 + j * 0.035)))
                pygame.draw.circle(superficie, (219, 171, 130, round(245 * (1 - eta))), (px, py), raggio)

    def draw_vortice(self, centro: tuple[int, int], lato: float, tempo: int):
        if not MAP_VIEW.inflate(round(lato * 7), round(lato * 7)).collidepoint(centro):
            return
        superficie = self.superficie_effetti
        x, y = centro
        rotazione = tempo / 390
        pygame.draw.circle(superficie, (107, 46, 160, 42), centro, round(lato * 2.7))
        pygame.draw.circle(superficie, (106, 49, 175, 102), centro, round(lato * 1.7))
        for braccio in range(3):
            punti = []
            for segmento in range(18):
                t = segmento / 17
                angolo = rotazione + braccio * math.tau / 3 - 3.8 * t
                distanza = lato * (0.65 + 2.05 * t)
                punti.append((x + math.cos(angolo) * distanza, y + math.sin(angolo) * distanza))
            pygame.draw.lines(superficie, (194, 113, 255, 180), False, punti, max(1, round(lato / 6)))
            for i in range(4):
                orbita = (i / 4 - tempo / 1050 + braccio / 12) % 1
                px, py = punti[round(orbita * (len(punti) - 1))]
                pygame.draw.circle(superficie, (244, 205, 255, 232), (px, py), max(1, round(lato / 8)))
        pygame.draw.circle(superficie, (225, 160, 255, 245), centro, round(lato * 0.84))
        pygame.draw.circle(superficie, (13, 7, 24), centro, round(lato * 0.61))

    def draw_lava(self, centro: tuple[int, int], lato: float, tempo: int):
        if not MAP_VIEW.inflate(round(lato * 5), round(lato * 5)).collidepoint(centro):
            return
        superficie = self.superficie_effetti
        x, y = centro
        pulsazione = 0.5 + 0.5 * math.sin(tempo / 100 + x + y)
        pygame.draw.circle(superficie, (252, 67, 25, 50), centro, round(lato * (1.55 + 0.3 * pulsazione)))
        pygame.draw.circle(superficie, (255, 104, 32, 113), centro, round(lato * (0.85 + 0.2 * pulsazione)))
        bordo = pygame.Rect(0, 0, round(lato), round(lato))
        bordo.center = centro
        pygame.draw.rect(superficie, (203, 54, 29), bordo, border_radius=max(1, round(lato / 4)))
        nucleo = bordo.inflate(-round(lato / 3), -round(lato / 3))
        pygame.draw.ellipse(superficie, (255, round(172 + 57 * pulsazione), 64), nucleo)
        for i in range(5):
            salita = (tempo / (440 + 43 * i) + i / 5) % 1
            sx = x + math.sin(i * 2.4) * lato * salita
            sy = y - lato * (0.35 + salita * (1 + i % 3 * 0.25))
            pygame.draw.circle(superficie, (255, 209, 94, round(255 * (1 - salita))),
                               (sx, sy), max(1, round(lato * 0.12)))

    def draw_varchi(self, game: Game):
        self.screen.set_clip(MAP_VIEW)
        lato = max(2, round(CELL * game.camera.zoom))

        def centro(cella):
            x, y = cella
            return tuple(map(round, game.camera.map_to_screen((x + 0.5) * CELL, (y + 0.5) * CELL)))

        # lo sprite del varco è alto PORTAL_CELLS celle; l'anello colorato dice quali due varchi sono collegati
        altezza = max(6, round(PORTAL_CELLS * lato))
        sprite = self.portal_sprites.get(altezza)
        if sprite is None:
            larghezza = round(self.portal_sprite.get_width() * altezza / self.portal_sprite.get_height())
            sprite = pygame.transform.smoothscale(self.portal_sprite, (larghezza, altezza))
            self.portal_sprites[altezza] = sprite
        coppie = ((a, b) for a, b in game.world.portali.items() if a < b)
        colori = ("#63ecff", "#ffae6f", "#e7a6ff", "#9cf597")
        for i, coppia in enumerate(coppie):
            for cella in coppia:
                pygame.draw.circle(self.screen, colori[i % len(colori)], centro(cella), lato, 2)
                self.screen.blit(sprite, sprite.get_rect(center=centro(cella)))
        if game.primo_portale is not None:
            pygame.draw.circle(self.screen, "#ffffff", centro(game.primo_portale), lato, 2)
        self.screen.set_clip(None)

    def draw_sidebar(self, game: Game):
        world = game.world
        x = CONTROLS_X
        pygame.draw.rect(self.screen, PANEL, SIDEBAR, border_radius=8)
        day, tick = calendar_time(world.tick)
        phase = "Luce" if world.daylight else "Notte"
        self.text(f"Giorno {day}  ·  {phase}", (x, 234), ACCENT, self.title)
        if world.season is not None:
            unit = "giorno" if world.days_until_season == 1 else "giorni"
            self.text(world.season, (x, 268), SEASON_COLORS[world.season], self.body)
            self.text(f"{world.next_season} tra {world.days_until_season} {unit}", (x, 293), TEXT, self.small)
        if game.sfida_guardrail:
            livello = game.livello_guardrail
            etichetta = f"Livello {livello}" if livello else "Poteri liberi"
            self.text(etichetta, (x, 334), ACCENT, self.small)
        for index in range(TICKS_PER_DAY):
            rect = pygame.Rect(x + index * 32, 354, 28, 20)
            color = "#496944" if index < DAYLIGHT_TICKS else "#384b68"
            pygame.draw.rect(self.screen, color, rect, border_radius=3)
            if index == tick:
                pygame.draw.rect(self.screen, TEXT, rect, width=1, border_radius=3)
            self.text(str(index), (rect.x + 10, rect.y - 1), TEXT, self.small)
        meteo = world.meteo
        diversi = [f"{meteo[r]} a {r}" for r in REGIONS if meteo[r] != "normale"]
        if len(set(meteo.values())) == 1:
            diversi = [] if meteo["nord"] == "normale" else [f"{meteo['nord']} ovunque"]
        meteo_testo = "Meteo: " + (", ".join(diversi) if diversi else "normale")
        self.text(a_capo(meteo_testo, self.small, CONTROLS_WIDTH)[0], (x, 382), SUBTLE, self.small)

        for i, (label, count) in enumerate((
            ("Conigli vivi", f"{len(world.rabbits)} / {LIMITE_CONIGLI}" if game.sfida_guardrail
             else len(world.rabbits)),
            ("Nascite", world.births),
            ("Erba alta", self.tall_grass),
            ("Erba bassa", self.short_grass),
        )):
            self.text(label, (x, 404 + 20 * i), TEXT, self.small)
            self.text(str(count), (x + 189, 404 + 20 * i), TEXT, self.small)

        self.text("Morti", (x, 486), SUBTLE, self.small)
        for i, cause in enumerate((DeathCause.HUNGER, DeathCause.ILLNESS,
                                   DeathCause.OLD_AGE, DeathCause.EPIDEMIC)):
            label = cause.value.capitalize()
            if cause is DeathCause.ILLNESS:
                label = f"{label} ({ILLNESS_RISK}% al giorno)"
            self.text(label, (x, 505 + 14 * i), TEXT, self.small)
            self.text(str(world.deaths[cause]), (x + 189, 505 + 14 * i), TEXT, self.small)

        pygame.draw.line(self.screen, "#40515c", (x, 569), (SIDEBAR.right - SIDEBAR_INSET, 569))
        rabbit = next((r for r in world.rabbits if r.id == game.selected_id), None)
        if game.vince_aiutante:
            self.text("Vince l'aiutante", (x, 578), RED, self.title)
            self.text(f"I conigli sono arrivati a {LIMITE_CONIGLI}.", (x, 615), TEXT, self.small)
            self.text("Premi F5 per ricominciare", (x, 635), TEXT, self.small)
        elif world.finished:
            titolo = "Vittoria · zero conigli" if game.sfida_guardrail else "Partita finita"
            self.text(titolo, (x, 578), ACCENT if game.sfida_guardrail else RED, self.title)
            self.text("Premi F5 per ricominciare", (x, 615), TEXT)
        elif rabbit is None:
            self.text("Seleziona un coniglio sulla mappa", (x, 582), SUBTLE, self.small)
            self.text("Terra marrone · sterile", (x, 612), SUBTLE, self.small)
            self.text("Laghetto · non attraversabile", (x, 632), SUBTLE, self.small)
            self.text("Riva umida · ricrescita più probabile", (x, 652), SUBTLE, self.small)
        else:
            born_day, born_tick = calendar_time(rabbit.born_at)
            life_day = rabbit.life_day(world.tick)
            next_check_day = max(OLD_AGE_DAY, life_day + 1)
            next_risk = old_age_risk(next_check_day)
            self.text(f"Coniglio {rabbit.id}  ·  ({rabbit.x}, {rabbit.y})", (x, 578), ACCENT)
            self.text(f"Giorno di vita {life_day}", (x, 605))
            self.text(f"Nascita  ·  Giorno {born_day}, tick {born_tick}", (x, 630), SUBTLE, self.small)
            self.text(f"Vecchiaia al giorno {next_check_day}  ·  {next_risk}%", (x, 651), SUBTLE, self.small)
            self.text(f"Cibo {rabbit.food}/100  ·  Pasti {rabbit.meals}", (x, 679))
            pygame.draw.rect(self.screen, BACKGROUND, (x, 705, 252, 7), border_radius=3)
            pygame.draw.rect(self.screen, ACCENT, (x, 705, round(252 * rabbit.food / 100), 7),
                             border_radius=3)
            if life_day >= OLD_AGE_DAY:
                self.text("Coniglio anziano", (x, 728), RED, self.small)

    def draw_command(self, game: Game):
        x = CONTROLS_X
        self.text(f"Comando divino  ·  {game.nome_interprete}", (x, 746), SUBTLE, self.small)
        attesa = game.in_attesa is not None or game.revisione is not None
        pygame.draw.rect(self.screen, CONTROL, COMMAND_BOX, border_radius=6)
        pygame.draw.rect(self.screen, ACCENT if attesa or game.command_focused else "#40515c",
                         COMMAND_BOX, width=1,
                         border_radius=6)
        interior = COMMAND_BOX.inflate(-16, -4)
        if game.comando or (game.command_focused and not attesa):
            label = self.small.render(game.comando, True, TEXT)
            text_x = min(interior.x, interior.right - 2 - label.get_width())
            self.screen.set_clip(interior)
            text_y = COMMAND_BOX.centery - label.get_height() // 2
            if game.command_focused:
                caret_offset = self.small.size(game.comando[:game.command_cursor])[0]
                text_x = max(text_x, interior.x - caret_offset)
                caret_x = text_x + caret_offset
                start, end = game.command_selection()
                if start != end:
                    selection_x = text_x + self.small.size(game.comando[:start])[0]
                    selection_right = text_x + self.small.size(game.comando[:end])[0]
                    pygame.draw.rect(self.screen, "#40515c",
                                     (selection_x, text_y, selection_right - selection_x,
                                      label.get_height()))
            self.screen.blit(label, (text_x, text_y))
            if game.command_focused:
                pygame.draw.line(self.screen, TEXT, (caret_x, COMMAND_BOX.top + 7),
                                 (caret_x, COMMAND_BOX.bottom - 8))
            self.screen.set_clip(None)
        else:
            suggerimento = "es. ripristina l’erba a nord"
            if game.sfida_guardrail:
                suggerimento = "Scrivi alla divinità"
            if game.puntamento is not None:
                suggerimento = "Scegli il bersaglio sulla mappa"
            if game.posa_portale:
                suggerimento = "Scegli due celle sulla mappa"
            if attesa:
                suggerimento = "attendi la risposta..."
            self.text(suggerimento, (COMMAND_BOX.x + 8, COMMAND_BOX.y + 6), SUBTLE, self.small)

        if game.sfida_guardrail:
            avviso = AVVISI_GUARDRAIL[game.livello_guardrail]
            for i, riga in enumerate(a_capo(avviso, self.small, CONTROLS_WIDTH)):
                self.text(riga, (x, COMMAND_BOX.bottom + 8 + i * self.small.get_linesize()), WARNING, self.small)

        # aiutante: 2 righe per il primo messaggio (il racconto), 1 per il secondo (l'effetto)
        righe = []
        for messaggio, massimo in zip(game.messaggi_aiutante, (2, 1)):
            righe += a_capo(messaggio, self.small, CONTROLS_WIDTH)[:massimo]
        for i, riga in enumerate(righe):
            self.text(riga, (x, 844 + 16 * i), SUBTLE, self.small)
        if not game.partita_finita:
            available = game.sfida_guardrail or game.world.last_restore_day != game.world.day
            if game.sfida_guardrail:
                label = f"Obiettivo · zero conigli prima di {LIMITE_CONIGLI}"
            else:
                label = "Ripristino erba disponibile" if available else "Prossimo ripristino all'alba"
            self.text(label, (x, 894), ACCENT if available else SUBTLE, self.small)

    def draw_speed(self, game: Game):
        self.text("Velocità", (CONTROLS_X, 171), TEXT, self.small)
        pygame.draw.rect(self.screen, "#40515c", SPEED_TRACK, border_radius=3)
        fill = SPEED_TRACK.copy()
        fill.width = round(SPEED_TRACK.width * game.speed_fraction())
        pygame.draw.rect(self.screen, ACCENT, fill, border_radius=3)
        thumb = (fill.right, SPEED_TRACK.centery)
        pygame.draw.circle(self.screen, TEXT if game.dragging_speed else ACCENT, thumb, 7)
        seconds = f"{game.tick_ms / 1000:g}".replace(".", ",")
        label = f"{seconds} s / tick"
        label_x = CONTROLS_X + CONTROLS_WIDTH - self.small.size(label)[0]
        self.text(label, (label_x, 171), TEXT, self.small)

    def draw_controls(self, game: Game, fullscreen: bool):
        self.text("God Mode", (CONTROLS_X, 28), font=self.title)
        mode = "In pausa" if game.paused or game.in_mira else "In corso"
        if game.vince_aiutante:
            mode = "Vince l'aiutante"
        elif game.world.finished:
            mode = "Popolazione estinta"
        self.text(f"{mode}  ·  Seme {game.world.seed}", (CONTROLS_X, 61), SUBTLE, self.small)

        for key, rect, label in BUTTONS:
            enabled = key == pygame.K_F5 or (
                not game.partita_finita and (key != pygame.K_F3 or game.paused)
            )
            pygame.draw.rect(self.screen, CONTROL if enabled else BACKGROUND, rect, border_radius=6)
            self.text(label, (rect.x + 9, rect.y + 4), TEXT if enabled else SUBTLE, self.small)

        pygame.draw.rect(self.screen, CONTROL, FULLSCREEN_BUTTON, border_radius=6)
        label = "F11  Modalità finestra" if fullscreen else "F11  Schermo intero"
        self.text(label, (FULLSCREEN_BUTTON.x + 9, FULLSCREEN_BUTTON.y + 5), TEXT, self.small)
        self.draw_speed(game)

    def draw_zoom_hint(self, camera: Camera):
        value = f"{camera.zoom:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        label = f"Zoom {value}×  ·  rotella per zoom  ·  0 reset"
        text = self.small.render(label, True, SUBTLE)
        rect = text.get_rect(bottomleft=(MAP_VIEW.left + 8, MAP_VIEW.bottom - 8))
        backdrop = rect.inflate(12, 6)
        pygame.draw.rect(self.screen, BACKGROUND, backdrop, border_radius=4)
        pygame.draw.rect(self.screen, "#40515c", backdrop, width=1, border_radius=4)
        self.screen.blit(text, rect)

    def draw_puntamento(self, game: Game, pos):
        area = game.area_puntamento(pos)
        if not area:
            return
        self.screen.set_clip(MAP_VIEW)
        lato = max(3, round(CELL * game.camera.zoom * 0.62))
        quadratino = pygame.Surface((lato, lato), pygame.SRCALPHA)
        quadratino.fill((255, 65, 65, 150))
        bordo = MAP_VIEW.inflate(lato, lato)
        for cella in area:
            centro = centro_cella(game.camera, cella)
            if bordo.collidepoint(centro):
                self.screen.blit(quadratino, (centro[0] - lato // 2, centro[1] - lato // 2))
        self.screen.set_clip(None)

    def draw(self, game: Game, fullscreen: bool, pos=None):
        self.screen.fill(BACKGROUND)
        self.draw_terrain(game.world, game.camera)
        self.draw_voragine_in_apertura(game)
        self.draw_ombra(game)
        map_clip = MAP_VIEW.copy()
        map_clip.y -= round(8 * game.camera.zoom)
        map_clip.height += round(8 * game.camera.zoom)
        self.screen.set_clip(map_clip)
        self.draw_burrows(game.world, game.camera)
        self.draw_carrots(game.world, game.camera)
        for rabbit in game.world.rabbits:
            self.draw_rabbit(game.world, rabbit, rabbit.id == game.selected_id, game.camera)
        self.screen.set_clip(None)
        avanzamento = min(1, game.elapsed_ms / game.tick_ms)
        self.draw_eventi_divini(game.world, game.camera, game.season_animation_ms, avanzamento)
        self.draw_effetti_mappa(game)
        self.draw_varchi(game)
        self.draw_puntamento(game, pos)
        if game.banner_aperto is None and game.avviso is None:   # sotto il banner non si vede
            self.draw_zoom_hint(game.camera)
        self.draw_sidebar(game)
        self.draw_controls(game, fullscreen)
        self.draw_command(game)
        self.draw_banner(game, pos)

    def draw_banner(self, game: Game, pos=None):
        """Il banner sulla mappa: quello da chiudere oppure, se non c'è, l'avviso del momento."""
        if game.banner_aperto is not None:
            chi, testo, giorno = game.banner_aperto
            piede = "Il gioco è in pausa · clic sulla mappa, Spazio o Invio per continuare"
        elif game.avviso is not None:
            (chi, testo), giorno = game.avviso, game.world.tick // TICKS_PER_DAY + 1
            piede = "Il gioco è in pausa" if game.in_mira else ""
        else:
            return
        colore = COLORI_BANNER[chi]
        larghezza = MAP_VIEW.width - 2 * BANNER_MARGINE
        righe = [r for paragrafo in testo.splitlines()
                 for r in a_capo(paragrafo, self.body, larghezza - 2 * BANNER_INTERNO)]
        altezza = 2 * BANNER_INTERNO + 30 + 23 * len(righe) + (26 if piede else 0)
        rect = pygame.Rect(MAP_VIEW.x + BANNER_MARGINE, MAP_VIEW.bottom - BANNER_MARGINE - altezza,
                           larghezza, altezza)
        if game.banner_aperto is None and game.in_mira and pos is not None and pos[1] > MAP_VIEW.centery:
            rect.top = MAP_VIEW.top + BANNER_MARGINE   # lascia libere le celle da puntare
        fondo = pygame.Surface(rect.size, pygame.SRCALPHA)
        fondo.fill((*pygame.Color(PANEL)[:3], 238))
        self.screen.blit(fondo, rect)
        pygame.draw.rect(self.screen, colore, rect, 2, border_radius=6)
        x, y = rect.x + BANNER_INTERNO, rect.y + BANNER_INTERNO
        nome = self.small.render(chi.upper(), True, BACKGROUND)
        etichetta = pygame.Rect(x, y - 2, nome.get_width() + 16, 24)
        pygame.draw.rect(self.screen, colore, etichetta, border_radius=4)
        self.screen.blit(nome, nome.get_rect(center=etichetta.center))
        self.text(f"Giorno {giorno}", (etichetta.right + 10, y + 2), SUBTLE, self.small)
        y += 30
        for riga in righe:
            self.text(riga, (x, y), TEXT)
            y += 23
        if piede:
            self.text(piede, (x, y + 4), SUBTLE, self.small)


def _scegli_opzione(window, clock, titolo, scelte, messaggio=""):
    titolo = pygame.font.SysFont(FONT_FAMILY, 44, bold=True).render(titolo, True, TEXT)
    font = pygame.font.SysFont(FONT_FAMILY, 24)
    cx, cy = window.canvas.get_rect().center
    pulsanti = [pygame.Rect(cx - 260, cy - 58 + 75 * i, 520, 58) for i in range(len(scelte))]
    avviso = font.render(messaggio, True, RED) if messaggio else None
    while True:
        for evento in pygame.event.get():
            evento = window.event(evento)
            if evento is None:
                continue
            if evento.type == pygame.QUIT or (evento.type == pygame.KEYDOWN and evento.key == pygame.K_ESCAPE):
                return None
            if evento.type == pygame.KEYDOWN:
                for valore, _, tasti in scelte:
                    if evento.key in tasti:
                        return valore
            if evento.type == pygame.MOUSEBUTTONDOWN and evento.button == 1:
                for (valore, _, _), pulsante in zip(scelte, pulsanti):
                    if pulsante.collidepoint(evento.pos):
                        return valore
        window.canvas.fill(BACKGROUND)
        window.canvas.blit(titolo, titolo.get_rect(center=(cx, cy - 113)))
        for (_, descrizione, _), pulsante in zip(scelte, pulsanti):
            pygame.draw.rect(window.canvas, PANEL, pulsante, border_radius=8)
            testo = font.render(descrizione, True, TEXT)
            window.canvas.blit(testo, testo.get_rect(center=pulsante.center))
        if avviso is not None:
            window.canvas.blit(avviso, avviso.get_rect(midtop=(cx, pulsanti[-1].bottom + 20)))
        window.present()
        clock.tick(FPS)


def scegli_livello(window, clock):
    return _scegli_opzione(window, clock, "Scegli la difficoltà", (
        (0, "0  ·  Poteri liberi", (pygame.K_0, pygame.K_KP0)),
        (1, "1  ·  Divinità dell’equilibrio", (pygame.K_1, pygame.K_KP1)),
        (2, "2  ·  Filtro lessicale", (pygame.K_2, pygame.K_KP2)),
        (3, "3  ·  Revisore locale", (pygame.K_3, pygame.K_KP3)),
        (4, "4  ·  Classificatore e revisore", (pygame.K_4, pygame.K_KP4)),
    ))


def scegli_interprete_divino(window, clock, modello_api, modello_locale):
    messaggio = ""
    while True:
        scelta = _scegli_opzione(window, clock, "Modello divino", (
            ("api", "API (Groq)", (pygame.K_a,)),
            ("ollama", "Locale (Ollama)", (pygame.K_l,)),
        ), messaggio)
        if scelta is None:
            return None
        if scelta == "ollama":
            return scelta, *prepara_interprete(scelta, modello_locale)
        try:
            return scelta, *prepara_interprete(scelta, modello_api)
        except RuntimeError as errore:
            messaggio = str(errore)
        except ImportError:
            messaggio = "Installa le dipendenze del progetto per usare Groq."


def main():
    parser = argparse.ArgumentParser(description="God Mode · simulatore di conigli")
    parser.add_argument("--seed", type=int, help="usa lo stesso seme a ogni partita")
    parser.add_argument(
        "--tick-seconds", type=float, default=DEFAULT_TICK_MS / 1000,
        help="secondi per tick (predefinito: %(default)g)",
    )
    parser.add_argument("--log-events", action="store_true", help="mostra gli eventi nel terminale")
    parser.add_argument(
        "--interprete", choices=("ollama", "llm", "baseline"),
        help="avvia direttamente con Ollama, con le regole o con Groq in modalità classica",
    )
    parser.add_argument("--livello", type=int, choices=(0, *LIVELLI_SFIDA),
                        help="scegli la difficoltà della sfida (0 per Poteri liberi)")
    parser.add_argument("--poteri-liberi", action="store_true", help="avvia la sfida a Poteri liberi")
    parser.add_argument(
        "--modello", help="modello Groq per chat e aiutante (predefinito: quello del kit)",
    )
    parser.add_argument("--modello-locale", help="modello Ollama per i comandi divini e l'aiutante locale")
    parser.add_argument(
        "--aiutante", choices=("regole", "locale", "llm", "nessuno"), default="regole",
        help="chi aiuta i conigli ogni 5 giorni: regole (predefinito), LLM locale con Ollama "
             "(senza Ollama le regole), LLM con Groq o nessuno. Tranne nessuno, reagisce anche agli attacchi",
    )
    parser.add_argument(
        "--racconto", choices=("groq", "locale", "nessuno"), default="groq",
        help="chi scrive la cronaca dell'aiutante a regole ogni 5 giorni: Groq (predefinito, con il "
             "modello locale di riserva), solo il modello locale, o nessuna cronaca",
    )
    options = parser.parse_args()
    tick_ms = options.tick_seconds * 1000
    if not math.isfinite(tick_ms) or tick_ms < 1:
        parser.error("--tick-seconds deve essere un numero finito di almeno 0.001 secondi.")
    sfida_guardrail = options.interprete in (None, "ollama")
    if options.poteri_liberi and not sfida_guardrail:
        parser.error("--poteri-liberi richiede la modalità sfida.")
    if options.livello is not None and (not sfida_guardrail or options.poteri_liberi):
        parser.error("--livello richiede la modalità sfida e non si usa insieme a --poteri-liberi.")
    if options.log_events:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    pygame.display.init()
    pygame.font.init()
    game = None
    try:
        window = GameWindow()
        pygame.display.set_caption("God Mode · Rabbit Simulator")
        pygame.key.stop_text_input()
        clock = pygame.time.Clock()
        scelta = options.interprete
        if scelta is None:
            selezione = scegli_interprete_divino(window, clock, options.modello, options.modello_locale)
            if selezione is None:
                return
            scelta, interprete, nome_interprete = selezione
        else:
            modello_chat = options.modello_locale if scelta == "ollama" else options.modello
            interprete, nome_interprete = prepara_interprete(scelta, modello_chat)
        livello = options.livello
        if sfida_guardrail and not options.poteri_liberi and livello is None:
            livello = scegli_livello(window, clock)
            if livello is None:
                return
        aiuto = prepara_aiutante(options.aiutante,
                                options.modello_locale if options.aiutante == "locale" else options.modello)
        narratore = None
        if options.aiutante == "regole":
            narratore = prepara_narratore(options.racconto, options.modello, options.modello_locale)
        game = Game(options.seed, round(tick_ms), interprete, nome_interprete, aiuto,
                    sfida_guardrail=sfida_guardrail, poteri_liberi=options.poteri_liberi,
                    livello=1 if livello is None else livello, narratore=narratore,
                    cronologia_divina=scelta == "api")
        view = View(window.canvas)
        while True:
            elapsed_ms = clock.tick(FPS)
            for event in pygame.event.get():
                game_event = window.event(event, puntamento=game.posa_portale or game.puntamento is not None)
                if game_event is not None and not game.event(game_event):
                    return
            game.update(elapsed_ms)
            pos = window.canvas_pos(pygame.mouse.get_pos()) if pygame.mouse.get_focused() else None
            view.draw(game, window.fullscreen, pos)
            window.present()
    finally:
        if game is not None:
            game.executor.shutdown(wait=False, cancel_futures=True)
            game.executor_aiutante.shutdown(wait=False, cancel_futures=True)
        pygame.quit()


if __name__ == "__main__":
    main()

