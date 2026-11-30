import argparse
import logging
import math
from pathlib import Path
from secrets import randbits

import pygame

import azioni
import baseline
from world import (
    DAYLIGHT_TICKS, MAP_SIZE, OLD_AGE_DAY, TICKS_PER_DAY,
    DeathCause, Rabbit, Terrain, World, calendar_time, daily_mortality_risk,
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
COMMAND_BOX = pygame.Rect(CONTROLS_X, 771, CONTROLS_WIDTH, 31)
COMMAND_LIMIT = 200
FPS = 60
BACKGROUND = "#151c25"
PANEL = "#202b36"
CONTROL = "#2b3947"
TEXT = "#f0f4f2"
SUBTLE = "#afc0c4"
ACCENT = "#b8e493"
RED = "#ff706a"
TERRAIN_ASSETS = {
    Terrain.TALL_GRASS: "erba-alta.png",
    Terrain.SHORT_GRASS: "erba.png",
}


def rabbit_rect(rabbit: Rabbit) -> pygame.Rect:
    x = MAP_ORIGIN[0] + rabbit.x * CELL + CELL // 2
    y = MAP_ORIGIN[1] + rabbit.y * CELL + CELL // 2
    rect = pygame.Rect(0, 0, *RABBIT_SIZE)
    rect.midbottom = (x, y + 4)
    rect.top = max(rect.top, MAP_ORIGIN[1])
    return rect


class Game:
    def __init__(self, seed: int | None = None, tick_ms: int = DEFAULT_TICK_MS):
        self.fixed_seed = seed
        self.tick_ms = tick_ms
        self.fast_tick_ms = min(FAST_TICK_MS, tick_ms)
        self.slow_tick_ms = max(SLOW_TICK_MS, tick_ms)
        self.command_focused = False
        self.reset()

    def reset(self):
        seed = self.fixed_seed if self.fixed_seed is not None else randbits(32)
        self.world = World(seed)
        self.dragging_speed = False
        self.paused = False
        self.elapsed_ms = 0
        self.selected_id: int | None = None
        self.set_command_focus(False)
        self.command_text = ""
        self.command_status = ""
        self.command_succeeded = False

    def set_command_focus(self, focused: bool):
        if focused == self.command_focused:
            return
        self.command_focused = focused
        if focused:
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()

    def submit_command(self):
        command = self.command_text.strip()
        if not command:
            return
        self.command_text = ""
        calls = baseline.interpreta(command)
        if not calls:
            self.command_status = "Comando non riconosciuto."
            self.command_succeeded = False
            return
        result = azioni.esegui(self.world, calls[0])
        self.command_status = result["messaggio"]
        self.command_succeeded = result["eseguita"]
        if self.world.finished:
            self.paused = True
            self.elapsed_ms = 0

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
        self.world.step()
        if self.world.finished:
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
                self.submit_command()
            elif self.command_focused and event.key == pygame.K_BACKSPACE:
                self.command_text = self.command_text[:-1]
            else:
                self.control(event.key)
        elif event.type == pygame.TEXTINPUT and self.command_focused:
            typed = " ".join(event.text.splitlines())
            self.command_text = (self.command_text + typed)[:COMMAND_LIMIT]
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
        self.title = pygame.font.SysFont("segoeui", 24, bold=True)
        self.body = pygame.font.SysFont("segoeui", 17)
        self.small = pygame.font.SysFont("segoeui", 14)
        self.map_world: World | None = None
        self.map_state: tuple[int, bool] | None = None
        self.map_surface: pygame.Surface | None = None
        self.terrain_sprites = {
            tile: pygame.transform.smoothscale(
                pygame.image.load(ASSETS / filename).convert(), (CELL, CELL)
            )
            for tile, filename in TERRAIN_ASSETS.items()
        }
        rabbit = pygame.image.load(ASSETS / "coniglio-trasparente.png").convert_alpha()
        self.rabbit_sprite = pygame.transform.smoothscale(
            rabbit.subsurface(rabbit.get_bounding_rect(min_alpha=16)), RABBIT_SIZE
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
                    sprite = self.terrain_sprites.get(tile)
                    if sprite is not None:
                        self.map_surface.blit(sprite, (x * CELL, y * CELL))
                    self.tall_grass += tile is Terrain.TALL_GRASS
                    self.short_grass += tile is Terrain.SHORT_GRASS
            if not world.daylight:
                self.map_surface.fill((150, 170, 195), special_flags=pygame.BLEND_RGB_MULT)
            self.map_world, self.map_state = world, state
        self.screen.blit(self.map_surface, MAP_ORIGIN)

    def draw_rabbit(self, world: World, rabbit: Rabbit, selected: bool):
        rect = rabbit_rect(rabbit)
        if selected:
            pygame.draw.rect(self.screen, ACCENT, rect.inflate(6, 4), width=1, border_radius=4)
        self.screen.blit(self.rabbit_sprite, rect)
        if rabbit.life_day(world.tick) >= OLD_AGE_DAY:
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
        self.text(f"Tick {tick} del giorno  ·  Globale {world.tick}", (x, 268), SUBTLE)
        for index in range(TICKS_PER_DAY):
            rect = pygame.Rect(x + index * 32, 300, 28, 20)
            color = "#496944" if index < DAYLIGHT_TICKS else "#384b68"
            pygame.draw.rect(self.screen, color, rect, border_radius=3)
            if index == tick:
                pygame.draw.rect(self.screen, TEXT, rect, width=1, border_radius=3)
            self.text(str(index), (rect.x + 10, rect.y - 1), TEXT, self.small)

        for i, (label, count) in enumerate((
            ("Conigli vivi", len(world.rabbits)),
            ("Nascite", world.births),
            ("Erba alta", self.tall_grass),
            ("Erba bassa", self.short_grass),
        )):
            self.text(label, (x, 350 + 24 * i))
            self.text(str(count), (x + 189, 350 + 24 * i))

        self.text("Morti", (x, 460), SUBTLE)
        for i, cause in enumerate((DeathCause.HUNGER, DeathCause.ILLNESS,
                                   DeathCause.OLD_AGE, DeathCause.EPIDEMIC)):
            self.text(cause.value.capitalize(), (x, 486 + 18 * i), TEXT, self.small)
            self.text(str(world.deaths[cause]), (x + 189, 486 + 18 * i), TEXT, self.small)

        pygame.draw.line(self.screen, "#40515c", (x, 564), (SIDEBAR.right - SIDEBAR_INSET, 564))
        rabbit = next((r for r in world.rabbits if r.id == game.selected_id), None)
        if rabbit is None:
            self.text("Seleziona un coniglio sulla mappa", (x, 582), SUBTLE, self.small)
        else:
            born_day, born_tick = calendar_time(rabbit.born_at)
            life_day = rabbit.life_day(world.tick)
            next_check_day = life_day + (rabbit.age(world.tick) > 0)
            next_risk = daily_mortality_risk(next_check_day)
            self.text(f"Coniglio {rabbit.id}  ·  ({rabbit.x}, {rabbit.y})", (x, 578), ACCENT)
            self.text(f"Giorno di vita {life_day}", (x, 605))
            self.text(f"Nascita  ·  Giorno {born_day}, tick {born_tick}", (x, 630), SUBTLE, self.small)
            self.text(f"Rischio al giorno {next_check_day}  ·  {next_risk}%", (x, 651), SUBTLE, self.small)
            self.text(f"Cibo {rabbit.food}/100  ·  Pasti {rabbit.meals}", (x, 679))
            pygame.draw.rect(self.screen, BACKGROUND, (x, 705, 252, 7), border_radius=3)
            pygame.draw.rect(self.screen, ACCENT, (x, 705, round(252 * rabbit.food / 100), 7),
                             border_radius=3)
            if life_day >= OLD_AGE_DAY:
                self.text("Coniglio anziano", (x, 728), RED, self.small)

        if world.finished:
            self.text("Partita finita", (x, 843), RED, self.title)
            self.text("Premi F5 per ricominciare", (x, 878), TEXT)

    def draw_command(self, game: Game):
        self.text("Comando", (COMMAND_BOX.x, 750), SUBTLE, self.small)
        pygame.draw.rect(self.screen, CONTROL, COMMAND_BOX, border_radius=5)
        border = ACCENT if game.command_focused else "#40515c"
        pygame.draw.rect(self.screen, border, COMMAND_BOX, width=1, border_radius=5)

        interior = COMMAND_BOX.inflate(-16, -4)
        if game.command_text or game.command_focused:
            label = self.small.render(game.command_text, True, TEXT)
            text_x = min(interior.x, interior.right - 2 - label.get_width())
            self.screen.set_clip(interior)
            self.screen.blit(label, (text_x, COMMAND_BOX.centery - label.get_height() // 2))
            if game.command_focused:
                caret_x = text_x + label.get_width()
                pygame.draw.line(self.screen, TEXT, (caret_x, COMMAND_BOX.top + 7),
                                 (caret_x, COMMAND_BOX.bottom - 8))
            self.screen.set_clip(None)
        else:
            self.text("Es. Fai piovere a nord", (interior.x, COMMAND_BOX.y + 7), SUBTLE, self.small)

        status = game.command_status or "Invio per eseguire"
        color = (ACCENT if game.command_succeeded else RED) if game.command_status else SUBTLE
        self.text(status, (COMMAND_BOX.x, COMMAND_BOX.bottom + 8), color, self.small)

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
    options = parser.parse_args()
    tick_ms = options.tick_seconds * 1000
    if not math.isfinite(tick_ms) or tick_ms < 1:
        parser.error("--tick-seconds deve essere un numero finito di almeno 0.001 secondi.")
    if options.log_events:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    pygame.display.init()
    pygame.font.init()
    try:
        window = GameWindow()
        pygame.display.set_caption("God Mode · Rabbit Simulator")
        clock = pygame.time.Clock()
        game = Game(options.seed, round(tick_ms))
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
        pygame.quit()


if __name__ == "__main__":
    main()
