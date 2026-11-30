import logging
import math
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from functools import lru_cache
from random import Random


TICKS_PER_DAY = 8
DAYLIGHT_TICKS = 5
MATURE_AGE = 2 * TICKS_PER_DAY
END_OF_LONG_MOVES = 5 * TICKS_PER_DAY
REPRODUCTION_END_AGE = 7 * TICKS_PER_DAY
OLD_AGE_DAY = 15
MAP_SIZE = 128
INITIAL_RABBITS = 5
INITIAL_DISTANCE = 10
GRASS_REGROWTH = 5
REGIONS = ("nord", "sud", "ovest", "est", "centro")
GRASS_WEATHER_MULTIPLIER = {"normale": 1.0, "pioggia": 2.0, "siccita": 0.3, "inverno": 0.0}
HUNGER_PER_TICK = 5
WINTER_HUNGER_PER_TICK = 15
FOOD_PER_MEAL = 30
BIRTH_MIN_FOOD = 90
BIRTH_FOOD_COST = 40

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))
logger = logging.getLogger(__name__)


def calendar_time(tick: int) -> tuple[int, int]:
    day, tick_of_day = divmod(tick, TICKS_PER_DAY)
    return day + 1, tick_of_day


def daily_mortality_risk(life_day: int) -> int:
    days_at_lower_rate = min(life_day, OLD_AGE_DAY) - 1
    days_at_higher_rate = max(0, life_day - OLD_AGE_DAY)
    return min(99, 2 * days_at_lower_rate + 4 * days_at_higher_rate)


def regione_di(riga: int, colonna: int, lato: int) -> str:
    """Il terzo centrale è il centro. Altrove prevale il bordo più vicino."""
    terzo = lato // 3
    if terzo <= riga < lato - terzo and terzo <= colonna < lato - terzo:
        return "centro"
    distanze = (riga, lato - 1 - riga, colonna, lato - 1 - colonna)
    return min(zip(distanze, REGIONS), key=lambda coppia: coppia[0])[1]


@lru_cache(maxsize=4)
def celle_per_regione(lato: int) -> dict[str, list[tuple[int, int]]]:
    celle = {regione: [] for regione in REGIONS}
    for riga in range(lato):
        for colonna in range(lato):
            celle[regione_di(riga, colonna, lato)].append((riga, colonna))
    return celle


def quote_di_ricrescita(meteo: dict[str, str], lato: int, rng: Random) -> dict[str, int]:
    """Distribuisce la ricrescita proporzionalmente all'area e al meteo."""
    celle = celle_per_regione(lato)
    quote = {
        regione: GRASS_REGROWTH * len(celle[regione]) / (lato * lato)
        * GRASS_WEATHER_MULTIPLIER[meteo[regione]]
        for regione in REGIONS
    }
    intere = {regione: math.floor(quota) for regione, quota in quote.items()}
    da_dare = round(sum(quote.values())) - sum(intere.values())
    spareggio = {regione: rng.random() for regione in REGIONS}
    ordine = sorted(REGIONS, key=lambda r: (quote[r] - intere[r], spareggio[r]), reverse=True)
    for regione in ordine[:da_dare]:
        intere[regione] += 1
    return intere


class Terrain(Enum):
    SHORT_GRASS = "erba bassa"
    TALL_GRASS = "erba alta"
    WATER = "acqua"


class DeathCause(Enum):
    HUNGER = "fame"
    ILLNESS = "malattia"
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
    movement_blocked_until: int = 0

    @property
    def position(self) -> tuple[int, int]:
        return self.x, self.y

    @property
    def hunger(self) -> int:
        return 100 - self.food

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
    meteo: dict[str, str] = field(init=False, default_factory=lambda: dict.fromkeys(REGIONS, "normale"))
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

    def daily_death_cause(self, rabbit: Rabbit) -> DeathCause | None:
        age = rabbit.age(self.tick)
        if age != 1 and (age < TICKS_PER_DAY or age % TICKS_PER_DAY != 0):
            return None
        life_day = rabbit.life_day(self.tick)
        if self.rng.random() >= daily_mortality_risk(life_day) / 100:
            return None
        return DeathCause.OLD_AGE if life_day >= OLD_AGE_DAY else DeathCause.ILLNESS

    def regrow_grass(self):
        if all(evento == "normale" for evento in self.meteo.values()):
            short_grass = [
                (y, x) for y, row in enumerate(self.tiles) for x, tile in enumerate(row)
                if tile is Terrain.SHORT_GRASS
            ]
            patches = self.rng.sample(short_grass, min(GRASS_REGROWTH, len(short_grass)))
        else:
            regions = celle_per_regione(self.width)
            patches = []
            for region, quota in quote_di_ricrescita(self.meteo, self.width, self.rng).items():
                if quota:
                    short_grass = [(y, x) for y, x in regions[region]
                                   if self.tiles[y][x] is Terrain.SHORT_GRASS]
                    patches.extend(self.rng.sample(short_grass, min(quota, len(short_grass))))
        for y, x in patches:
            self.tiles[y][x] = Terrain.TALL_GRASS
        if patches:
            self.terrain_version += 1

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
                rabbit.food = min(100, rabbit.food + FOOD_PER_MEAL)
                rabbit.meals += 1
                rabbit.last_meal = self.tick
                logger.info("tick %d · coniglio %d · pasto %s", self.tick, rabbit.id,
                            rabbit.position)
                continue
            if self.tick < rabbit.movement_blocked_until:
                continue
            direction = self.rng.randrange(len(DIRECTIONS))
            age = rabbit.age(self.tick)
            distance = self.rng.randint(1, 2) if MATURE_AGE <= age < END_OF_LONG_MOVES else 1
            if not self.try_move(rabbit, occupied, direction, distance):
                blocked.append((rabbit, direction, distance))

        for rabbit, direction, distance in blocked:
            self.try_move(rabbit, occupied, direction, distance)

    def reproduce(self, parents: list[Rabbit], occupied: set[tuple[int, int]]) -> list[Rabbit]:
        newborns = []
        for rabbit in sorted(parents, key=lambda animal: animal.id):
            spaces = [(rabbit.x + dx, rabbit.y + dy) for dx, dy in DIRECTIONS]
            free = [(x, y) for x, y in spaces if self.is_free(x, y, occupied)]
            if free:
                child = self.new_rabbit(*self.rng.choice(free))
                newborns.append(child)
                occupied.add(child.position)
                rabbit.food -= BIRTH_FOOD_COST
                rabbit.movement_blocked_until = (self.tick // TICKS_PER_DAY + 1) * TICKS_PER_DAY
                logger.info("tick %d · coniglio %d · nascita del coniglio %d in %s",
                            self.tick, rabbit.id, child.id, child.position)
        self.births += len(newborns)
        return newborns

    def step(self):
        if self.finished:
            return

        self.tick += 1
        active = []
        for rabbit in self.rabbits:
            if self.tiles[rabbit.y][rabbit.x] is Terrain.WATER:
                self.record_death(rabbit, DeathCause.DROWNING)
            elif (cause := self.daily_death_cause(rabbit)) is not None:
                self.record_death(rabbit, cause)
            else:
                active.append(rabbit)
        if self.tick % TICKS_PER_DAY == 0:
            self.regrow_grass()

        occupied = {rabbit.position for rabbit in active}
        starving = {rabbit.id for rabbit in active if rabbit.food == 0}
        if self.daylight:
            self.daytime_actions(active, occupied)

        parents = [
            rabbit for rabbit in active
            if rabbit.last_meal == self.tick
            and rabbit.food >= BIRTH_MIN_FOOD
            and MATURE_AGE <= rabbit.age(self.tick) < REPRODUCTION_END_AGE
        ]
        newborns = self.reproduce(parents, occupied)

        survivors = []
        for rabbit in active:
            region = regione_di(rabbit.y, rabbit.x, self.width)
            hunger = WINTER_HUNGER_PER_TICK if self.meteo[region] == "inverno" else HUNGER_PER_TICK
            rabbit.food = max(0, rabbit.food - hunger)
            if rabbit.food == 0 and rabbit.id in starving:
                self.record_death(rabbit, DeathCause.HUNGER)
                continue
            survivors.append(rabbit)
        self.rabbits = survivors + newborns
