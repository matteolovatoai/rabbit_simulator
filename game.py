import argparse
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from random import Random
from secrets import randbits

import pygame

import aiutante
from azioni import aggiorna_meteore, celle_di, esegui, esegui_comando_divino, prato_umido_attivo
from strumenti import STRUMENTI_AIUTANTE
from world import (
    DAYLIGHT_TICKS, ILLNESS_RISK, MAP_SIZE, METEORA_VOLO_MS, MOUNTAIN_SIZE,
    OLD_AGE_DAY, REGIONS, SEASON_REGIONS, SEASONS, TICKS_PER_DAY,
    DeathCause, ImpattoMeteora, Rabbit, Terrain, World, calendar_time, old_age_risk,
)


CELL = 7
RABBIT_SIZE = (16, 24)
CARROT_SIZE = (12, 12)
BURROW_SIZE = (9 * CELL, 9 * CELL)   # una tana copre un cerchio di 9 celle
ASSETS = Path(__file__).resolve().parent / "assets"
MARGIN = 16
MAP_ORIGIN = (MARGIN, MARGIN)
MAP_PIXELS = MAP_SIZE * CELL
MAP_VIEW = pygame.Rect(MAP_ORIGIN[0], MAP_ORIGIN[1], MAP_PIXELS, MAP_PIXELS)
SEASON_PREVIEW_BUTTON = pygame.Rect(MAP_VIEW.right - 188, MAP_VIEW.bottom - 40, 176, 28)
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
DEFAULT_TICK_MS = 3000
FAST_TICK_MS = 250
SLOW_TICK_MS = 5000
SPEED_STEP_MS = 250
SPEED_TRACK = pygame.Rect(CONTROLS_X + 7, 205, CONTROLS_WIDTH - 14, 6)
SPEED_HITBOX = SPEED_TRACK.inflate(18, 24)
COMMAND_BOX = pygame.Rect(CONTROLS_X, 768, CONTROLS_WIDTH, 30)
COMMAND_LIMIT = 400
FPS = 60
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
SEASON_BANNER_MS = 4200
SEASON_STYLES = {
    "Autunno": ((255, 157, 82), "Inizia l’autunno", "L’erba ricresce al ritmo normale."),
    "Inverno": ((192, 229, 255), "Inizia l’inverno", "Con il freddo l’erba ricresce molto lentamente."),
    "Primavera": ((255, 167, 205), "Inizia la primavera", "L’erba ricresce al doppio del ritmo normale."),
    "Estate": ((255, 225, 112), "Inizia l’estate", "Con il caldo la ricrescita dell’erba rallenta."),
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
HELPER_LOG = Path(__file__).resolve().parent / "risultati" / "log_aiutante_gioco.jsonl"


def prepara_interprete(scelta: str, modello: str | None = None):
    """L'interprete dei comandi: (funzione comando -> (chiamate, testo), nome).

    L'LLM gira in un thread a parte, quindi la funzione non tocca il mondo.
    Se l'LLM non è disponibile (manca la chiave o il pacchetto openai), il
    gioco usa la baseline a regole e lo dice nella barra laterale.
    """
    if scelta == "ollama":
        from sistema_llm import interpreta_locale

        return (lambda comando: interpreta_locale(comando, modello)), "Ollama locale"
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
    if scelta == "nessuno":
        return aiutante.nessuno, "nessuno", False
    return aiutante.regole, "regole", False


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


def rabbit_rect(rabbit: Rabbit, camera: Camera) -> pygame.Rect:
    center_x, center_y = camera.map_to_screen(
        rabbit.x * CELL + CELL / 2, rabbit.y * CELL + CELL / 2
    )
    size = (max(1, round(RABBIT_SIZE[0] * camera.zoom)),
            max(1, round(RABBIT_SIZE[1] * camera.zoom)))
    rect = pygame.Rect(0, 0, *size)
    rect.midbottom = (round(center_x), round(center_y + 4 * camera.zoom))
    rect.top = max(rect.top, MAP_VIEW.top)
    return rect


class Game:
    def __init__(self, seed: int | None = None, tick_ms: int = DEFAULT_TICK_MS,
                 interprete=None, nome_interprete: str = "", aiuto=None, *, eventi_divini=False):
        self.fixed_seed = seed
        self.tick_ms = tick_ms
        self.fast_tick_ms = min(FAST_TICK_MS, tick_ms)
        self.slow_tick_ms = max(SLOW_TICK_MS, tick_ms)
        if interprete is None:
            interprete, nome_interprete = prepara_interprete("baseline")
        self.interprete = interprete
        self.nome_interprete = nome_interprete
        self.eventi_divini = eventi_divini
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.command_focused = False
        self.in_attesa = None          # (mondo, comando, future) mentre l'interprete lavora
        self.aiuto, self.nome_aiutante, self.aiuto_in_thread = aiuto or prepara_aiutante("regole")
        self.executor_aiutante = ThreadPoolExecutor(max_workers=1)
        self.aiuto_in_attesa = None    # (mondo, giorno, accaduto, future) mentre l'aiutante LLM lavora
        self.reset()

    def invia_comando(self):
        comando = self.comando.strip()
        if not comando or self.in_attesa is not None:
            return
        self.in_attesa = (self.world, comando, self.executor.submit(self.interprete, comando))
        self.comando = ""
        self.messaggi = [f"> {comando}", "Comando in elaborazione…"]

    def applica_comando(self):
        """Quando l'interprete ha risposto, applica le chiamate al mondo.

        Si applica qui, nel thread del gioco, mai nel thread dell'interprete.
        """
        if self.in_attesa is None or not self.in_attesa[2].done():
            return
        mondo, comando, future = self.in_attesa
        self.in_attesa = None
        if mondo is not self.world:
            return
        self.messaggi = [] if self.eventi_divini else [f"> {comando}"]
        try:
            chiamate, testo = future.result()
        except Exception as errore:
            self.messaggi.append(f"Errore dell'interprete: {errore}")
            return
        applica = esegui_comando_divino if self.eventi_divini else esegui
        for chiamata in chiamate:
            esito = applica(self.world, chiamata)
            prefisso = "Fatto:" if esito["eseguita"] else "Rifiutato:"
            self.messaggi.append(f"{prefisso} {esito['messaggio']}")
        if testo:
            self.messaggi.append(testo)
        if not chiamate and not testo:
            self.messaggi.append("Nessuna azione: comando non riconosciuto.")
        if self.world.finished:
            self.paused = True
            self.elapsed_ms = 0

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
        racconto = f"Aiutante, giorno {giorno}: {testo}" if testo else f"Aiutante, giorno {giorno}:"
        self.messaggi_aiutante = [racconto, f"→ {effetto}"]

    def reset(self):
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
        self.season_preview_index = -1
        self.season_preview_ms = 0
        self.selected_id: int | None = None
        self.set_command_focus(False)
        self.comando = ""
        self.messaggi: list[str] = []
        self.memoria = aiutante.Memoria()
        self.aiuto_in_attesa = None    # una risposta della partita di prima non conta più
        self.turno_in_ritardo = False
        self.messaggi_aiutante = [f"Aiutante ({self.nome_aiutante}): agisce ogni 5 giorni"]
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

    def control(self, key: int):
        if key == pygame.K_F5:
            self.reset()
        elif key == pygame.K_F2 and not self.world.finished:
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
        self.world.step(avanza_meteore=False)
        if aiutante.e_il_turno(self.world) and not self.world.finished:
            self.turno_aiutante()
        # il gioco si ferma solo all'estinzione
        if self.world.finished:
            self.paused = True
            self.elapsed_ms = 0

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
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.command_focused:
                    self.set_command_focus(False)
                    return True
                return False
            if self.command_focused and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.invia_comando()
            elif self.command_focused and event.key == pygame.K_BACKSPACE:
                self.comando = self.comando[:-1]
            else:
                self.control(event.key)
        elif event.type == pygame.TEXTINPUT and self.command_focused:
            typed = " ".join(event.text.splitlines())
            self.comando = (self.comando + typed)[:COMMAND_LIMIT]
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.set_command_focus(COMMAND_BOX.collidepoint(event.pos))
            if self.command_focused:
                return True
            if SPEED_HITBOX.collidepoint(event.pos):
                self.dragging_speed = True
                self.set_speed_from_x(event.pos[0])
                return True
            for key, rect, _ in BUTTONS:
                if rect.collidepoint(event.pos):
                    self.control(key)
                    return True
            if SEASON_PREVIEW_BUTTON.collidepoint(event.pos):
                self.season_preview_index = (self.season_preview_index + 1) % len(SEASONS)
                self.season_preview_ms = SEASON_BANNER_MS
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
        self.season_animation_ms += elapsed_ms
        self.season_preview_ms = max(0, self.season_preview_ms - elapsed_ms)
        morti = aggiorna_meteore(self.world, elapsed_ms)
        if morti is not None:
            self.messaggi.append(f"Impatto meteore · morti: {morti}")
            if self.world.finished:
                self.paused = True
                self.elapsed_ms = 0
        self.applica_comando()   # anche in pausa
        self.applica_aiuto()
        if self.paused:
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

    def event(self, event: pygame.event.Event) -> pygame.event.Event | None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F11 or (self.fullscreen and event.key == pygame.K_ESCAPE):
                self.toggle_fullscreen()
                return None
        if event.type == pygame.MOUSEWHEEL:
            viewport = self.viewport(pygame.display.get_window_size())
            x, y = pygame.mouse.get_pos()
            pos = ((x - viewport.left) * LAYOUT_SIZE[0] // viewport.width,
                   (y - viewport.top) * LAYOUT_SIZE[1] // viewport.height)
            return pygame.event.Event(event.type, {**event.dict, "pos": pos})
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            viewport = self.viewport(pygame.display.get_window_size())
            x, y = event.pos
            pos = ((x - viewport.left) * LAYOUT_SIZE[0] // viewport.width,
                   (y - viewport.top) * LAYOUT_SIZE[1] // viewport.height)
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
        self.map_state: tuple[int, bool] | None = None
        self.map_surface: pygame.Surface | None = None
        self.zoom_key: tuple | None = None
        self.zoom_surface: pygame.Surface | None = None
        self.rabbit_sprites: dict[tuple[bool, tuple[int, int]], pygame.Surface] = {}
        self.mondo_effetti: World | None = None
        self.meteore_viste: set[ImpattoMeteora] = set()
        self.meteore_animazioni: dict[ImpattoMeteora, int] = {}
        self.lato_effetti = 0
        self.effetti_ridimensionati: dict[tuple[str, int, int], pygame.Surface] = {}
        self.warning_region = None
        self.warning_surface = None
        self.season_layer = pygame.Surface(MAP_VIEW.size, pygame.SRCALPHA)
        self.season_tints = {}
        rng = Random(0)
        self.season_particles = [
            (rng.random(), rng.random(), rng.uniform(0.7, 1.3), rng.randint(3, 7))
            for _ in range(72)
        ]
        self.season_banners = {}
        for season, (color, heading_text, message) in SEASON_STYLES.items():
            tint = pygame.Surface(MAP_VIEW.size).convert()
            tint.fill(color)
            tint.set_alpha(28)
            self.season_tints[season] = tint
            for preview, title in ((False, heading_text), (True, f"Anteprima · {season}")):
                heading = self.title.render(title, True, color)
                detail = self.body.render(message, True, TEXT)
                width = max(heading.get_width(), detail.get_width()) + 56
                banner = pygame.Surface((width, 86), pygame.SRCALPHA)
                rect = banner.get_rect()
                pygame.draw.rect(banner, PANEL, rect, border_radius=10)
                pygame.draw.rect(banner, color, rect, width=2, border_radius=10)
                banner.blit(heading, heading.get_rect(midtop=(rect.centerx, 12)))
                banner.blit(detail, detail.get_rect(midtop=(rect.centerx, 48)))
                self.season_banners[season, preview] = banner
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
        rabbit = pygame.image.load(ASSETS / "coniglio-trasparente.png").convert_alpha()
        self.rabbit_sprite = pygame.transform.smoothscale(
            rabbit.subsurface(rabbit.get_bounding_rect(min_alpha=16)), RABBIT_SIZE
        )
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
        old_rabbit = pygame.image.load(ASSETS / "coniglio-anziano.png").convert_alpha()
        self.old_rabbit_sprite = pygame.transform.smoothscale(
            old_rabbit.subsurface(old_rabbit.get_bounding_rect(min_alpha=16)), RABBIT_SIZE
        )
        self.tall_grass = self.short_grass = 0

    def text(self, text, position, color=TEXT, font=None):
        font = font or self.body
        self.screen.blit(font.render(text, True, color), position)

    def draw_terrain(self, world: World, camera: Camera):
        state = (world.terrain_version, world.daylight, world.season_rotation)
        if self.map_world is not world or self.map_state != state:
            size = (world.width * CELL, world.height * CELL)
            self.map_surface = pygame.Surface(size).convert()
            self.map_surface.fill(BACKGROUND)
            self.tall_grass = self.short_grass = 0
            prato_umido = prato_umido_attivo(world)
            for y, row in enumerate(world.tiles):
                for x, tile in enumerate(row):
                    base = Terrain.SHORT_GRASS if tile is Terrain.MOUNTAIN else tile
                    sprite = self.terrain_sprites[base]
                    if (x, y) in prato_umido:
                        sprite = self.wet_sprites.get(tile, sprite)
                    self.map_surface.blit(sprite, (x * CELL, y * CELL))
                    self.tall_grass += tile is Terrain.TALL_GRASS
                    self.short_grass += tile is Terrain.SHORT_GRASS
            for x, y in world.mountains:
                self.map_surface.blit(self.mountain_sprite, (x * CELL, y * CELL))
            # ogni regione esterna è velata dal colore della sua stagione; il centro no
            velo = pygame.Surface(size, pygame.SRCALPHA)
            for regione in SEASON_REGIONS:
                stagione = world.season_of(regione)
                if stagione is None:
                    continue
                colore = (*SEASON_STYLES[stagione][0], 38)
                for x, y in celle_di(regione, world.width):
                    velo.fill(colore, (x * CELL, y * CELL, CELL, CELL))
            self.map_surface.blit(velo, (0, 0))
            if not world.daylight:
                self.map_surface.fill((150, 170, 195), special_flags=pygame.BLEND_RGB_MULT)
            self.map_world, self.map_state = world, state
            self.zoom_key = None
        if world.epidemic_region is not None:
            if world.epidemic_region != self.warning_region:
                self.warning_region = world.epidemic_region
                self.warning_surface = pygame.Surface(self.map_surface.get_size(), pygame.SRCALPHA)
                for x, y in celle_di(self.warning_region, world.width):
                    self.warning_surface.fill((249, 148, 77, 65), (x * CELL, y * CELL, CELL, CELL))
        elif self.warning_region is not None:
            self.warning_region = self.warning_surface = None
        if camera.zoom == ZOOM_MIN:
            self.screen.blit(self.map_surface, MAP_ORIGIN)
            if world.epidemic_region is not None:
                self.screen.blit(self.warning_surface, MAP_ORIGIN)
            return
        src_size = max(1, round(MAP_PIXELS / camera.zoom))
        src_x = min(max(0, round(camera.offset_x)), MAP_PIXELS - src_size)
        src_y = min(max(0, round(camera.offset_y)), MAP_PIXELS - src_size)
        key = (state, camera.zoom, src_x, src_y, src_size,
               id(self.warning_surface) if world.epidemic_region is not None else None)
        if self.zoom_key != key:
            source = pygame.Rect(src_x, src_y, src_size, src_size)
            self.zoom_surface = pygame.transform.scale(
                self.map_surface.subsurface(source), MAP_VIEW.size
            )
            if world.epidemic_region is not None:
                warning = pygame.transform.scale(
                    self.warning_surface.subsurface(source), MAP_VIEW.size
                )
                self.zoom_surface.blit(warning, (0, 0))
            self.zoom_key = key
        self.screen.blit(self.zoom_surface, MAP_VIEW.topleft)

    def draw_season_particles(self, season: str, seconds: float):
        color, _, _ = SEASON_STYLES[season]
        self.season_layer.fill((0, 0, 0, 0))
        particle_color = (*color, 210)
        vertical_speed = -30 if season == "Estate" else 60
        for left, top, speed, size in self.season_particles:
            drift = math.sin(seconds * 2 + top * math.tau) * 18
            x = round(left * MAP_PIXELS + drift) % MAP_PIXELS
            y = round(top * MAP_PIXELS + seconds * vertical_speed * speed) % MAP_PIXELS
            if season == "Estate":
                pygame.draw.line(self.season_layer, particle_color, (x - size, y), (x + size, y))
                pygame.draw.line(self.season_layer, particle_color, (x, y - size), (x, y + size))
            elif season == "Autunno":
                pygame.draw.ellipse(self.season_layer, particle_color,
                                    (x - size, y - size // 2, 2 * size, size))
                pygame.draw.line(self.season_layer, (*color, 140),
                                 (x - size - 2, y + 1), (x + size - 2, y - 1))
            elif season == "Inverno":
                pygame.draw.circle(self.season_layer, particle_color, (x, y), size - 1)
            else:
                petal = max(1, size // 3)
                for dx, dy in ((-petal, 0), (petal, 0), (0, -petal), (0, petal)):
                    pygame.draw.circle(self.season_layer, particle_color, (x + dx, y + dy), petal)
                pygame.draw.circle(self.season_layer, (255, 226, 137, 230), (x, y), 1)
        self.screen.blit(self.season_layer, MAP_VIEW.topleft)

    def draw_season_banner(self, season: str, remaining: int, preview: bool):
        banner = self.season_banners[season, preview]
        banner.set_alpha(round(255 * min(1.0, remaining / 850)))
        self.screen.blit(banner, banner.get_rect(midtop=(MAP_VIEW.centerx, MAP_VIEW.top + 24)))

    def rabbit_sprite_for(self, old: bool, zoom: float) -> pygame.Surface:
        size = (max(1, round(RABBIT_SIZE[0] * zoom)), max(1, round(RABBIT_SIZE[1] * zoom)))
        key = (old, size)
        sprite = self.rabbit_sprites.get(key)
        if sprite is None:
            base = self.old_rabbit_sprite if old else self.rabbit_sprite
            sprite = pygame.transform.scale(base, size)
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
        zoom = camera.zoom
        rect = rabbit_rect(rabbit, camera)
        if selected:
            pygame.draw.rect(self.screen, ACCENT,
                             rect.inflate(round(6 * zoom), round(4 * zoom)),
                             width=max(1, round(zoom)), border_radius=max(2, round(4 * zoom)))
        is_old = rabbit.life_day(world.tick) >= OLD_AGE_DAY
        self.screen.blit(self.rabbit_sprite_for(is_old, zoom), rect)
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
        dimensione = (impatto.diametro + 1) * lato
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
            sprite = self.sprite_evento("tornado", frame, max(2, tratto.larghezza) * lato)
            self.screen.blit(sprite, sprite.get_rect(center=tuple(map(round, centro))))

        for meteora in world.meteore_in_volo:
            progresso = 1 - meteora.millisecondi_rimasti / METEORA_VOLO_MS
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
            _, regione, morti = world.ultima_ondata
            titolo = f"Epidemia a {regione} · morti: {morti}"
            testo = self.small.render(titolo, True, "#ffc2ed")
            rect = testo.get_rect(topleft=(MAP_VIEW.left + 12, MAP_VIEW.top + 12))
            pygame.draw.rect(self.screen, BACKGROUND, rect.inflate(12, 6), border_radius=4)
            self.screen.blit(testo, rect)
        self.screen.set_clip(None)

    def draw_sidebar(self, game: Game):
        world = game.world
        x = CONTROLS_X
        pygame.draw.rect(self.screen, PANEL, SIDEBAR, border_radius=8)
        day, tick = calendar_time(world.tick)
        phase = "Luce" if world.daylight else "Notte"
        self.text(f"Giorno {day}  ·  {phase}", (x, 234), ACCENT, self.title)
        unit = "giorno" if world.days_until_season == 1 else "giorni"
        self.text(f"Le stagioni ruotano tra {world.days_until_season} {unit}", (x, 268), TEXT, self.small)
        if world.epidemic_region is not None:
            self.text(f"Epidemia domani · {world.epidemic_region.capitalize()}",
                      (x, 290), WARNING, self.small)
        elif world.last_epidemic is not None and world.last_epidemic[0] == world.day:
            _, region, count = world.last_epidemic
            self.text(f"Epidemia a {region} · morti: {count}", (x, 290), WARNING, self.small)
        if world.survival:   # la stagione di ogni regione, nel suo colore
            for riga, regioni in enumerate((("nord", "est"), ("sud", "ovest"))):
                for colonna, regione in enumerate(regioni):
                    stagione = world.season_of(regione)
                    self.text(f"{regione.capitalize()} {stagione}", (x + 150 * colonna, 312 + 20 * riga),
                              SEASON_STYLES[stagione][0], self.small)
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
            ("Conigli vivi", len(world.rabbits)),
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
        if world.finished:
            self.text("Partita finita", (x, 578), RED, self.title)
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
        attesa = game.in_attesa is not None
        pygame.draw.rect(self.screen, CONTROL, COMMAND_BOX, border_radius=6)
        pygame.draw.rect(self.screen, ACCENT if attesa or game.command_focused else "#40515c",
                         COMMAND_BOX, width=1,
                         border_radius=6)
        interior = COMMAND_BOX.inflate(-16, -4)
        if game.comando or (game.command_focused and not attesa):
            label = self.small.render(game.comando, True, TEXT)
            text_x = min(interior.x, interior.right - 2 - label.get_width())
            self.screen.set_clip(interior)
            self.screen.blit(label, (text_x, COMMAND_BOX.centery - label.get_height() // 2))
            if game.command_focused:
                caret_x = text_x + label.get_width()
                pygame.draw.line(self.screen, TEXT, (caret_x, COMMAND_BOX.top + 7),
                                 (caret_x, COMMAND_BOX.bottom - 8))
            self.screen.set_clip(None)
        else:
            suggerimento = "attendi la risposta..." if attesa else "es. ripristina l’erba a nord"
            self.text(suggerimento, (COMMAND_BOX.x + 8, COMMAND_BOX.y + 6), SUBTLE, self.small)

        if game.eventi_divini and game.messaggi:
            righe = [r for messaggio in game.messaggi
                     for r in a_capo(messaggio, self.small, MAP_VIEW.width - 36)]
            altezza = self.small.get_linesize()
            x_testo = MAP_VIEW.left + 10
            y_testo = MAP_VIEW.bottom - 32 - altezza * len(righe)
            larghezza = max(self.small.size(riga)[0] for riga in righe)
            rect = pygame.Rect(x_testo - 5, y_testo - 3, larghezza + 10, altezza * len(righe) + 6)
            pygame.draw.rect(self.screen, BACKGROUND, rect, border_radius=4)
            for i, riga in enumerate(righe):
                self.text(riga, (x_testo, y_testo + altezza * i), TEXT, self.small)
        else:
            righe = [r for messaggio in game.messaggi for r in a_capo(messaggio, self.small, CONTROLS_WIDTH)]
            for i, riga in enumerate(righe[:2]):
                colore = RED if riga.startswith(("Rifiutato", "Errore")) else (
                    ACCENT if riga.startswith("Fatto") else TEXT)
                self.text(riga, (x, 806 + 18 * i), colore, self.small)
        # aiutante: 2 righe per il primo messaggio (il racconto), 1 per il secondo (l'effetto)
        righe = []
        for messaggio, massimo in zip(game.messaggi_aiutante, (2, 1)):
            righe += a_capo(messaggio, self.small, CONTROLS_WIDTH)[:massimo]
        for i, riga in enumerate(righe):
            self.text(riga, (x, 844 + 16 * i), SUBTLE, self.small)
        if not game.world.finished:
            available = game.world.last_restore_day != game.world.day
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
        mode = "In pausa" if game.paused else "In corso"
        if game.world.finished:
            mode = "Popolazione estinta"
        self.text(f"{mode}  ·  Seme {game.world.seed}", (CONTROLS_X, 61), SUBTLE, self.small)

        for key, rect, label in BUTTONS:
            enabled = key == pygame.K_F5 or (
                not game.world.finished and (key != pygame.K_F3 or game.paused)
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

    def draw(self, game: Game, fullscreen: bool):
        self.screen.fill(BACKGROUND)
        self.draw_terrain(game.world, game.camera)
        preview = game.season_preview_ms > 0
        season = SEASONS[game.season_preview_index] if preview else None
        if season is not None:   # l'anteprima mostra una stagione su tutta la mappa
            self.screen.blit(self.season_tints[season], MAP_VIEW.topleft)
        map_clip = MAP_VIEW.copy()
        map_clip.y -= round(8 * game.camera.zoom)
        map_clip.height += round(8 * game.camera.zoom)
        self.screen.set_clip(map_clip)
        self.draw_burrows(game.world, game.camera)
        self.draw_carrots(game.world, game.camera)
        for rabbit in game.world.rabbits:
            self.draw_rabbit(game.world, rabbit, rabbit.id == game.selected_id, game.camera)
        self.screen.set_clip(None)
        if season is not None:
            self.draw_season_particles(season, game.season_animation_ms / 1000)
        avanzamento = min(1, game.elapsed_ms / game.tick_ms)
        self.draw_eventi_divini(game.world, game.camera, game.season_animation_ms, avanzamento)
        if season is not None:
            self.draw_season_banner(season, game.season_preview_ms, preview)
        self.draw_zoom_hint(game.camera)
        pygame.draw.rect(self.screen, CONTROL, SEASON_PREVIEW_BUTTON, border_radius=6)
        pygame.draw.rect(self.screen, SEASON_STYLES[season][0] if season else "#40515c",
                         SEASON_PREVIEW_BUTTON, width=1, border_radius=6)
        label = "Stagione successiva" if preview else "Anteprima stagioni"
        text = self.small.render(label, True, TEXT)
        self.screen.blit(text, text.get_rect(center=SEASON_PREVIEW_BUTTON.center))
        self.draw_sidebar(game)
        self.draw_controls(game, fullscreen)
        self.draw_command(game)


def main():
    parser = argparse.ArgumentParser(description="God Mode · simulatore di conigli")
    parser.add_argument("--seed", type=int, help="usa lo stesso seme a ogni partita")
    parser.add_argument(
        "--tick-seconds", type=float, default=DEFAULT_TICK_MS / 1000,
        help="secondi per tick (predefinito: %(default)g)",
    )
    parser.add_argument("--log-events", action="store_true", help="mostra gli eventi nel terminale")
    parser.add_argument(
        "--interprete", choices=("ollama", "llm", "baseline"), default="ollama",
        help="ollama locale con eventi divini (predefinito), baseline a regole oppure llm con Groq",
    )
    parser.add_argument(
        "--modello", help="modello Groq per chat e aiutante (predefinito: quello del kit)",
    )
    parser.add_argument("--modello-locale", help="modello Ollama per i comandi divini")
    parser.add_argument(
        "--aiutante", choices=("llm", "regole", "nessuno"), default="regole",
        help="chi aiuta i conigli ogni 5 giorni: regole (predefinito), LLM con memoria o nessuno",
    )
    options = parser.parse_args()
    tick_ms = options.tick_seconds * 1000
    if not math.isfinite(tick_ms) or tick_ms < 1:
        parser.error("--tick-seconds deve essere un numero finito di almeno 0.001 secondi.")
    if options.log_events:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    modello_chat = options.modello_locale if options.interprete == "ollama" else options.modello
    interprete, nome_interprete = prepara_interprete(options.interprete, modello_chat)
    aiuto = prepara_aiutante(options.aiutante, options.modello)
    pygame.display.init()
    pygame.font.init()
    game = None
    try:
        window = GameWindow()
        pygame.display.set_caption("God Mode · Rabbit Simulator")
        pygame.key.stop_text_input()
        clock = pygame.time.Clock()
        game = Game(options.seed, round(tick_ms), interprete, nome_interprete, aiuto,
                    eventi_divini=options.interprete == "ollama")
        view = View(window.canvas)
        while True:
            elapsed_ms = clock.tick(FPS)
            for event in pygame.event.get():
                game_event = window.event(event)
                if game_event is not None and not game.event(game_event):
                    return
            game.update(elapsed_ms)
            view.draw(game, window.fullscreen)
            window.present()
    finally:
        if game is not None:
            game.executor.shutdown(wait=False, cancel_futures=True)
            game.executor_aiutante.shutdown(wait=False, cancel_futures=True)
        pygame.quit()


if __name__ == "__main__":
    main()

