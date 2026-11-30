import argparse
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secrets import randbits

import pygame

from azioni import celle_di, esegui
from world import (
    DAYLIGHT_TICKS, ILLNESS_RISK, MAP_SIZE, OLD_AGE_DAY, REGIONS, SPRING_START_DAY, TICKS_PER_DAY,
    DeathCause, Rabbit, Terrain, World, calendar_time, old_age_risk,
)


CELL = 7
RABBIT_SIZE = (16, 24)
ASSETS = Path(__file__).resolve().parent / "assets"
MARGIN = 16
MAP_ORIGIN = (MARGIN, MARGIN)
MAP_PIXELS = MAP_SIZE * CELL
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
COMMAND_LIMIT = 200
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
TERRAIN_ASSETS = {
    Terrain.TALL_GRASS: "erba-alta.png",
    Terrain.SHORT_GRASS: "erba.png",
    Terrain.BARREN: "terra.png",
    Terrain.WATER: "acqua.png",
}
GAME_LOG = Path(__file__).resolve().parent / "risultati" / "log_gioco.jsonl"


def prepara_interprete(scelta: str):
    """L'interprete dei comandi: (funzione comando -> (chiamate, testo), nome).

    L'LLM gira in un thread a parte, quindi la funzione non tocca il mondo.
    Se l'LLM non è disponibile (manca la chiave o il pacchetto openai), il
    gioco usa la baseline a regole e lo dice nella barra laterale.
    """
    if scelta == "llm":
        try:
            import sistema_llm
            sistema_llm.LOG = GAME_LOG   # i comandi del gioco non finiscono nel log della valutazione
            sistema_llm.configura("groq")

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


def rabbit_rect(rabbit: Rabbit) -> pygame.Rect:
    x = MAP_ORIGIN[0] + rabbit.x * CELL + CELL // 2
    y = MAP_ORIGIN[1] + rabbit.y * CELL + CELL // 2
    rect = pygame.Rect(0, 0, *RABBIT_SIZE)
    rect.midbottom = (x, y + 4)
    rect.top = max(rect.top, MAP_ORIGIN[1])
    return rect


class Game:
    def __init__(self, seed: int | None = None, tick_ms: int = DEFAULT_TICK_MS,
                 interprete=None, nome_interprete: str = ""):
        self.fixed_seed = seed
        self.tick_ms = tick_ms
        self.fast_tick_ms = min(FAST_TICK_MS, tick_ms)
        self.slow_tick_ms = max(SLOW_TICK_MS, tick_ms)
        if interprete is None:
            interprete, nome_interprete = prepara_interprete("baseline")
        self.interprete = interprete
        self.nome_interprete = nome_interprete
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.command_focused = False
        self.in_attesa = None          # (mondo, comando, future) mentre l'interprete lavora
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
        self.messaggi = [f"> {comando}"]
        try:
            chiamate, testo = future.result()
        except Exception as errore:
            self.messaggi.append(f"Errore dell'interprete: {errore}")
            return
        for chiamata in chiamate:
            esito = esegui(self.world, chiamata)
            prefisso = "Fatto:" if esito["eseguita"] else "Rifiutato:"
            self.messaggi.append(f"{prefisso} {esito['messaggio']}")
        if testo:
            self.messaggi.append(testo)
        if not chiamate and not testo:
            self.messaggi.append("Nessuna azione: comando non riconosciuto.")
        if self.world.finished:
            self.paused = True
            self.elapsed_ms = 0

    def reset(self):
        seed = self.fixed_seed if self.fixed_seed is not None else randbits(32)
        self.world = World(seed, survival=True)
        self.dragging_speed = False
        self.paused = False
        self.elapsed_ms = 0
        self.selected_id: int | None = None
        self.set_command_focus(False)
        self.comando = ""
        self.messaggi: list[str] = []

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
        previous_result = self.world.challenge_won
        self.world.step()
        if self.world.finished or self.world.challenge_won != previous_result:
            self.paused = True
            self.elapsed_ms = 0

    def select(self, pos: tuple[int, int]):
        px, py = pos[0] - MAP_ORIGIN[0], pos[1] - MAP_ORIGIN[1]
        x, y = px // CELL, py // CELL
        exact = next((r for r in self.world.rabbits if r.position == (x, y)), None)
        if exact is not None:
            self.selected_id = exact.id
            return
        for rabbit in reversed(self.world.rabbits):
            if rabbit_rect(rabbit).collidepoint(pos):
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
            self.select(event.pos)
        elif event.type == pygame.MOUSEMOTION and self.dragging_speed:
            self.set_speed_from_x(event.pos[0])
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging_speed:
                self.set_speed_from_x(event.pos[0])
            self.dragging_speed = False
        elif event.type == pygame.WINDOWFOCUSLOST:
            self.dragging_speed = False
            self.set_command_focus(False)
        return True

    def update(self, elapsed_ms: int):
        self.applica_comando()   # anche in pausa: il comando cambia subito il mondo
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
        self.warning_region = None
        self.warning_surface = None
        self.terrain_sprites = {
            tile: pygame.transform.smoothscale(
                pygame.image.load(ASSETS / filename).convert(), (CELL, CELL)
            )
            for tile, filename in TERRAIN_ASSETS.items()
        }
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
        old_rabbit = pygame.image.load(ASSETS / "coniglio-anziano.png").convert_alpha()
        self.old_rabbit_sprite = pygame.transform.smoothscale(
            old_rabbit.subsurface(old_rabbit.get_bounding_rect(min_alpha=16)), RABBIT_SIZE
        )
        self.tall_grass = self.short_grass = 0

    def text(self, text, position, color=TEXT, font=None):
        font = font or self.body
        self.screen.blit(font.render(text, True, color), position)

    def draw_terrain(self, world: World):
        state = (world.terrain_version, world.daylight)
        if self.map_world is not world or self.map_state != state:
            size = (world.width * CELL, world.height * CELL)
            self.map_surface = pygame.Surface(size).convert()
            self.map_surface.fill(BACKGROUND)
            self.tall_grass = self.short_grass = 0
            for y, row in enumerate(world.tiles):
                for x, tile in enumerate(row):
                    sprite = self.terrain_sprites[tile]
                    if (x, y) in world.wet_tiles:
                        sprite = self.wet_sprites.get(tile, sprite)
                    self.map_surface.blit(sprite, (x * CELL, y * CELL))
                    self.tall_grass += tile is Terrain.TALL_GRASS
                    self.short_grass += tile is Terrain.SHORT_GRASS
            if not world.daylight:
                self.map_surface.fill((150, 170, 195), special_flags=pygame.BLEND_RGB_MULT)
            self.map_world, self.map_state = world, state
        self.screen.blit(self.map_surface, MAP_ORIGIN)
        if world.epidemic_region is not None:
            if world.epidemic_region != self.warning_region:
                self.warning_region = world.epidemic_region
                self.warning_surface = pygame.Surface(self.map_surface.get_size(), pygame.SRCALPHA)
                for x, y in celle_di(self.warning_region, world.width):
                    self.warning_surface.fill((249, 148, 77, 65), (x * CELL, y * CELL, CELL, CELL))
            self.screen.blit(self.warning_surface, MAP_ORIGIN)

    def draw_rabbit(self, world: World, rabbit: Rabbit, selected: bool):
        rect = rabbit_rect(rabbit)
        if selected:
            pygame.draw.rect(self.screen, ACCENT, rect.inflate(6, 4), width=1, border_radius=4)
        is_old = rabbit.life_day(world.tick) >= OLD_AGE_DAY
        self.screen.blit(self.old_rabbit_sprite if is_old else self.rabbit_sprite, rect)
        if is_old:
            skull = pygame.Rect(rect.centerx - 4, rect.top - 8, 9, 7)
            pygame.draw.ellipse(self.screen, RED, skull)
            pygame.draw.rect(self.screen, RED, (skull.x + 2, skull.y + 5, 5, 3))
            pygame.draw.circle(self.screen, BACKGROUND, (skull.x + 2, skull.y + 3), 1)
            pygame.draw.circle(self.screen, BACKGROUND, (skull.x + 6, skull.y + 3), 1)

    def draw_sidebar(self, game: Game):
        world = game.world
        x = CONTROLS_X
        pygame.draw.rect(self.screen, PANEL, SIDEBAR, border_radius=8)
        day, tick = calendar_time(world.tick)
        phase = "Luce" if world.daylight else "Notte"
        self.text(f"Giorno {day}  ·  {phase}", (x, 234), ACCENT, self.title)
        unit = "giorno" if world.days_until_season == 1 else "giorni"
        self.text(f"{world.season} · {world.next_season} tra {world.days_until_season} {unit}",
                  (x, 268), TEXT, self.small)
        if world.epidemic_region is not None:
            self.text(f"Epidemia domani · {world.epidemic_region.capitalize()}",
                      (x, 290), WARNING, self.small)
        elif world.last_epidemic is not None and world.last_epidemic[0] == world.day:
            _, region, count = world.last_epidemic
            self.text(f"Epidemia a {region} · morti: {count}", (x, 290), WARNING, self.small)
        if world.challenge_won is None:
            self.text(f"Traguardo: primavera al giorno {SPRING_START_DAY + 1}", (x, 312), TEXT, self.small)
            self.text(f"Nascite invernali: {world.winter_births} / 1", (x, 332), TEXT, self.small)
        else:
            result = "Sfida superata" if world.challenge_won else "Sfida fallita"
            self.text(f"{result} · Nascite invernali: {world.winter_births}", (x, 312),
                      ACCENT if world.challenge_won else RED, self.small)
            if game.paused and not world.finished:
                self.text("F2 per continuare · F5 per riprovare", (x, 332), SUBTLE, self.small)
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

        pygame.draw.line(self.screen, "#40515c", (x, 564), (SIDEBAR.right - SIDEBAR_INSET, 564))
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

        righe = [r for messaggio in game.messaggi for r in a_capo(messaggio, self.small, CONTROLS_WIDTH)]
        for i, riga in enumerate(righe[:5]):
            colore = RED if riga.startswith(("Rifiutato", "Errore")) else (
                ACCENT if riga.startswith("Fatto") else TEXT)
            self.text(riga, (x, 806 + 18 * i), colore, self.small)
        if not game.world.finished:
            available = game.world.last_restore_day != game.world.day
            label = "Ripristino erba disponibile" if available else "Prossimo ripristino all'alba"
            self.text(label, (x, 888), ACCENT if available else SUBTLE, self.small)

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

    def draw(self, game: Game, fullscreen: bool):
        self.screen.fill(BACKGROUND)
        self.draw_terrain(game.world)
        map_clip = self.map_surface.get_rect(topleft=MAP_ORIGIN)
        map_clip.y -= 8
        map_clip.height += 8
        self.screen.set_clip(map_clip)
        for rabbit in game.world.rabbits:
            self.draw_rabbit(game.world, rabbit, rabbit.id == game.selected_id)
        self.screen.set_clip(None)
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
        "--interprete", choices=("llm", "baseline"), default="baseline",
        help="baseline a regole (predefinita) o LLM (serve GROQ_API_KEY nel .env)",
    )
    options = parser.parse_args()
    tick_ms = options.tick_seconds * 1000
    if not math.isfinite(tick_ms) or tick_ms < 1:
        parser.error("--tick-seconds deve essere un numero finito di almeno 0.001 secondi.")
    if options.log_events:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    interprete, nome_interprete = prepara_interprete(options.interprete)
    pygame.display.init()
    pygame.font.init()
    game = None
    try:
        window = GameWindow()
        pygame.display.set_caption("God Mode · Rabbit Simulator")
        pygame.key.stop_text_input()
        clock = pygame.time.Clock()
        game = Game(options.seed, round(tick_ms), interprete, nome_interprete)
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
        pygame.quit()


if __name__ == "__main__":
    main()
