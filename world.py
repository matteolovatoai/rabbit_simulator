import logging
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from random import Random


TICKS_PER_DAY = 8
DAYLIGHT_TICKS = 5
MATURE_AGE = 2 * TICKS_PER_DAY
OLD_AGE = 5 * TICKS_PER_DAY
LIFESPAN = 7 * TICKS_PER_DAY
BIRTH_COOLDOWN = 2 * TICKS_PER_DAY
MAP_SIZE = 128
INITIAL_RABBITS = 5
INITIAL_DISTANCE = 10
GRASS_REGROWTH = 15

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))
logger = logging.getLogger(__name__)


def calendar_time(tick: int) -> tuple[int, int]:
    day, tick_of_day = divmod(tick, TICKS_PER_DAY)
    return day + 1, tick_of_day


class Terrain(Enum):
    SHORT_GRASS = "erba bassa"
    TALL_GRASS = "erba alta"
    WATER = "acqua"


class DeathCause(Enum):
    HUNGER = "fame"
    OLD_AGE = "vecchiaia"
    DROWNING = "annegamento"
    EPIDEMIC = "epidemia"


@dataclass
class Rabbit:
    id: int
    x: int
    y: int
    born_at: int
    food: int = 100
    meals: int = 0
    last_meal: int | None = None
    last_birth: int | None = None

    @property
    def position(self) -> tuple[int, int]:
        return self.x, self.y

    def age(self, tick: int) -> int:
        return tick - self.born_at

    def life_day(self, tick: int) -> int:
        return self.age(tick) // TICKS_PER_DAY + 1


@dataclass
class World:
    seed: int = 42
    width: int = field(init=False, default=MAP_SIZE)
    height: int = field(init=False, default=MAP_SIZE)
    rng: Random = field(init=False, repr=False)
    tiles: list[list[Terrain]] = field(init=False)
    rabbits: list[Rabbit] = field(init=False)
    tick: int = field(init=False, default=0)
    births: int = field(init=False, default=0)
    deaths: Counter[DeathCause] = field(init=False, default_factory=Counter)
    terrain_version: int = field(init=False, default=0)
    next_id: int = field(init=False, default=1, repr=False)

    def __post_init__(self):
        self.rng = Random(self.seed)
        self.tiles = [[Terrain.TALL_GRASS] * self.width for _ in range(self.height)]
        self.rabbits = []
        candidates = [(x, y) for y in range(self.height) for x in range(self.width)]
        for _ in range(INITIAL_RABBITS):
            x, y = self.rng.choice(candidates)
            self.rabbits.append(self.new_rabbit(x, y))
            candidates = [
                (cx, cy) for cx, cy in candidates
                if abs(x - cx) + abs(y - cy) >= INITIAL_DISTANCE
            ]

    @property
    def daylight(self) -> bool:
        return self.tick % TICKS_PER_DAY < DAYLIGHT_TICKS

    @property
    def finished(self) -> bool:
        return not self.rabbits

    def new_rabbit(self, x: int, y: int) -> Rabbit:
        rabbit = Rabbit(self.next_id, x, y, born_at=self.tick)
        self.next_id += 1
        return rabbit

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def set_water(self, x: int, y: int):
        """Aggiornamento del terreno da parte del motore."""
        if not self.in_bounds(x, y):
            raise ValueError("Cella fuori dalla mappa.")
        if self.tiles[y][x] is not Terrain.WATER:
            self.tiles[y][x] = Terrain.WATER
            self.terrain_version += 1
        survivors = []
        for rabbit in self.rabbits:
            if rabbit.position == (x, y):
                self.record_death(rabbit, DeathCause.DROWNING)
            else:
                survivors.append(rabbit)
        self.rabbits = survivors

    def record_death(self, rabbit: Rabbit, cause: DeathCause):
        self.deaths[cause] += 1
        logger.info("tick %d · coniglio %d · morte per %s", self.tick, rabbit.id, cause.value)

    def regrow_grass(self):
        # Con il meteo normale è la regola di sempre (15 celle a caso); il meteo
        # dei comandi del giocatore la cambia. Import locale: azioni importa world.
        from azioni import ricrescita_del_giorno
        ricrescita_del_giorno(self)

    def is_free(self, x: int, y: int, occupied: set[tuple[int, int]]) -> bool:
        return (
            self.in_bounds(x, y)
            and (x, y) not in occupied
            and self.tiles[y][x] is not Terrain.WATER
        )

    def try_move(self, rabbit: Rabbit, occupied: set[tuple[int, int]], direction: int,
                 distance: int) -> bool:
        start = rabbit.position
        for offset in range(len(DIRECTIONS)):
            dx, dy = DIRECTIONS[(direction + offset) % len(DIRECTIONS)]
            x, y = rabbit.x + dx, rabbit.y + dy
            if not self.is_free(x, y, occupied):
                continue
            if distance == 2 and self.is_free(x + dx, y + dy, occupied):
                x, y = x + dx, y + dy
            occupied.remove(start)
            rabbit.x, rabbit.y = x, y
            occupied.add(rabbit.position)
            logger.info("tick %d · coniglio %d · movimento %s → %s", self.tick, rabbit.id,
                        start, rabbit.position)
            return True
        return False

    def daytime_actions(self, active: list[Rabbit], occupied: set[tuple[int, int]]):
        self.rng.shuffle(active)
        blocked = []
        for rabbit in active:
            can_eat = (
                self.tiles[rabbit.y][rabbit.x] is Terrain.TALL_GRASS
                and (rabbit.last_meal is None or self.tick - rabbit.last_meal >= 2)
            )
            if can_eat and (rabbit.food < 100 or self.rng.random() < 0.5):
                self.tiles[rabbit.y][rabbit.x] = Terrain.SHORT_GRASS
                self.terrain_version += 1
                rabbit.food = min(100, rabbit.food + 30)
                rabbit.meals += 1
                rabbit.last_meal = self.tick
                logger.info("tick %d · coniglio %d · pasto %s", self.tick, rabbit.id,
                            rabbit.position)
                continue
            direction = self.rng.randrange(len(DIRECTIONS))
            age = rabbit.age(self.tick)
            distance = self.rng.randint(1, 2) if MATURE_AGE <= age < OLD_AGE else 1
            if not self.try_move(rabbit, occupied, direction, distance):
                blocked.append((rabbit, direction, distance))

        for rabbit, direction, distance in blocked:
            self.try_move(rabbit, occupied, direction, distance)

    def reproduce(self, active: list[Rabbit], occupied: set[tuple[int, int]]) -> list[Rabbit]:
        newborns = []
        survivors = []
        for rabbit in sorted(active, key=lambda animal: animal.id):
            age = rabbit.age(self.tick)
            if (
                MATURE_AGE <= age < OLD_AGE
                and rabbit.meals >= 2
                and (rabbit.last_birth is None or self.tick - rabbit.last_birth >= BIRTH_COOLDOWN)
            ):
                spaces = [(rabbit.x + dx, rabbit.y + dy) for dx, dy in DIRECTIONS]
                free = [(x, y) for x, y in spaces if self.is_free(x, y, occupied)]
                if free:
                    child = self.new_rabbit(*self.rng.choice(free))
                    newborns.append(child)
                    occupied.add(child.position)
                    rabbit.meals = 0
                    rabbit.last_birth = self.tick
                    rabbit.food = max(0, rabbit.food - 50)
                    logger.info("tick %d · coniglio %d · nascita del coniglio %d in %s",
                                self.tick, rabbit.id, child.id, child.position)
                    if rabbit.food == 0:
                        occupied.remove(rabbit.position)
                        self.record_death(rabbit, DeathCause.HUNGER)
                        continue
            survivors.append(rabbit)
        self.births += len(newborns)
        return survivors + newborns

    def step(self):
        if self.finished:
            return

        self.tick += 1
        active = []
        for rabbit in self.rabbits:
            if self.tiles[rabbit.y][rabbit.x] is Terrain.WATER:
                self.record_death(rabbit, DeathCause.DROWNING)
            elif rabbit.age(self.tick) >= LIFESPAN:
                self.record_death(rabbit, DeathCause.OLD_AGE)
            else:
                active.append(rabbit)
        if self.tick % TICKS_PER_DAY == 0:
            self.regrow_grass()

        occupied = {rabbit.position for rabbit in active}
        if self.daylight:
            self.daytime_actions(active, occupied)

        from azioni import consumo_fame  # 10 punti, 15 d'inverno; import locale come sopra
        fed = []
        for rabbit in active:
            rabbit.food = max(0, rabbit.food - consumo_fame(self, rabbit))
            if rabbit.food == 0:
                occupied.remove(rabbit.position)
                self.record_death(rabbit, DeathCause.HUNGER)
            else:
                fed.append(rabbit)
        self.rabbits = self.reproduce(fed, occupied)
