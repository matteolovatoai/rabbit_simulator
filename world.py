import logging
import os
from collections import Counter, deque
from dataclasses import dataclass, field
from enum import Enum
from random import Random


TICKS_PER_DAY = 8
DAYLIGHT_TICKS = 5
MATURE_AGE = 2 * TICKS_PER_DAY
END_OF_LONG_MOVES = 5 * TICKS_PER_DAY
DISPERSAL_CHANCE = 0.5      # nella sfida, metà dei giovani lascia la colonia
DISPERSAL_MIN_FOOD = 40     # sotto questo cibo il giovane torna a cercare erba
DISPERSAL_REACH = 30        # celle che un giovane percorre in 3 giorni (2 a passo)
BURROW_SEARCH = 40          # d'inverno un coniglio cerca una tana libera entro 40 passi
NEIGHBOUR_RADIUS = 5        # vicini: conigli entro 5 celle in orizzontale e in verticale
CROWD_LIMIT = 8             # con almeno 8 vicini il coniglio si allontana dal gruppo
CARROT_SEARCH = 20          # un coniglio corre verso una carota entro 20 passi
BURROW_HUNGER = 50          # d'inverno va nella tana chi ha meno di 50 di cibo
HUNGRY_FOOD = 75            # sotto 75 di cibo si va verso l'erba più vicina; sopra si gira
WANDER_TURN = 0.05          # chi gira cambia direzione con probabilità 5% a passo
WANDER_MAX_JUMP = 3         # chi gira salta da 1 a 3 celle a passo
WANDER_EAT_BELOW = 90       # chi gira mangia l'erba su cui passa solo sotto 90 di cibo
WANDER_TO_EMPTY = 0.8       # quando cambia direzione, l'80% delle volte va verso la zona meno affollata
REPRODUCTION_END_AGE = 7 * TICKS_PER_DAY
ILLNESS_RISK = 2
OLD_AGE_DAY = 16
# Lato della mappa: 64 di default; GODMODE_MAPPA=128 torna alla mappa grande. Le regole sono tarate su 128: le lunghezze della
# geografia si scalano con in_scala, le quantità legate all'area con in_scala_area.
MAP_SIZE = int(os.environ.get("GODMODE_MAPPA", 64))
SCALA = MAP_SIZE / 128


def in_scala(n: float) -> int:
    """Una lunghezza tarata sulla mappa da 128, portata al lato attuale (almeno 1)."""
    return max(1, int(n * SCALA + 0.5))


def in_scala_area(n: float) -> float:
    """Una quantità legata all'area, tarata sulla mappa da 128."""
    return n * SCALA ** 2


DISPERSAL_REACH = in_scala(DISPERSAL_REACH)
BURROW_SEARCH = in_scala(BURROW_SEARCH)
CARROT_SEARCH = in_scala(CARROT_SEARCH)
INITIAL_RABBITS = 5
INITIAL_DISTANCE = in_scala(10)
STARTING_PASTURE_WIDTH = in_scala(42)
STARTING_PASTURE_HEIGHT = in_scala(18)
STARTING_PASTURE_TOP = in_scala(18)
# Posizioni scelte una volta sola, indipendenti dal seme della partita.
MOUNTAIN_ORIGINS = tuple((in_scala(x), in_scala(y)) for x, y in ((13, 43), (88, 36), (55, 87)))
# Sagoma dello sprite trasparente ridotta alla risoluzione delle celle.
_MOUNTAIN_MASK_128 = (
    ".............##...............",
    "............####..............",
    "............#####.............",
    "...........######.............",
    "...........#######............",
    "..........#########...........",
    "..........#########...........",
    ".........##########...........",
    "........############..##......",
    "........#################.....",
    ".......##################.....",
    ".......###################....",
    "......####################....",
    ".....#####################....",
    ".....######################...",
    "....#######################...",
    "....########################..",
    "...#########################..",
    "..###########################.",
    "..###########################.",
    ".#############################",
    "##############################",
    ".##########################...",
    ".....###################......",
)
MOUNTAIN_MASK = tuple(
    "".join(_MOUNTAIN_MASK_128[int(y / SCALA)][int(x / SCALA)]
            for x in range(in_scala(len(_MOUNTAIN_MASK_128[0]))))
    for y in range(in_scala(len(_MOUNTAIN_MASK_128)))
)
MOUNTAIN_SIZE = (len(MOUNTAIN_MASK[0]), len(MOUNTAIN_MASK))
GRASS_REGROWTH = max(1, round(in_scala_area(5)))
REGIONS = ("nord", "sud", "ovest", "est", "centro")
GRASS_WEATHER_MULTIPLIER = {"normale": 1.0, "pioggia": 2.0, "siccita": 0.3, "inverno": 0.0, "caldo": 1.0}
WEATHER_DAYS = 5   # un meteo diverso da "normale" dura 5 giorni, poi torna normale
SEASON_DAYS = 15
SEASONS = ("Autunno", "Inverno", "Primavera", "Estate")
SEASON_GROWTH = (1.0, 0.2, 2.0, 1.75)
EPIDEMIC_FIRST_DAY = 7      # giorno del mondo, contando da zero
EPIDEMIC_INTERVAL = 20
METEORA_VOLO_MS = 900
HUNGER_PER_DAY = 10          # cibo consumato alla fine di ogni giorno
WINTER_HUNGER_PER_DAY = 30   # d'inverno, nella regione del coniglio
FOOD_PER_MEAL = 30
BIRTH_MIN_FOOD = 90
BIRTH_FOOD_COST = 40
LITTER_MAX = 2              # nella sfida un parto fa 1 o 2 cuccioli
LITTER_EXTRA_COST = 20      # ogni cucciolo oltre il primo costa altri 20 di cibo

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))
logger = logging.getLogger(__name__)


def calendar_time(tick: int) -> tuple[int, int]:
    day, tick_of_day = divmod(tick, TICKS_PER_DAY)
    return day + 1, tick_of_day


def old_age_risk(life_day: int) -> int:
    return min(99, 10 * max(0, life_day - OLD_AGE_DAY + 1))


class Terrain(Enum):
    SHORT_GRASS = "erba bassa"
    TALL_GRASS = "erba alta"
    WATER = "acqua"
    ICE = "ghiaccio"
    BARREN = "terra sterile"
    MOUNTAIN = "montagna"
    CHASM = "voragine"


class DeathCause(Enum):
    HUNGER = "fame"
    ILLNESS = "malattia"
    OLD_AGE = "vecchiaia"
    DROWNING = "annegamento"
    EPIDEMIC = "epidemia"
    FIRE = "fuoco"
    TORNADO = "tornado"
    METEOR = "meteore"
    CHASM = "voragine"
    LAVA = "lava"
    BLACK_HOLE = "buco nero"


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
    # nella sfida: direzione in cui il giovane si allontana (giorni 3-5), -1 se resta
    dispersal: int | None = None
    # nella sfida: la direzione in cui gira un coniglio sazio
    wander: int | None = None
    # dopo una carota il coniglio non consuma cibo fino a questo passo compreso
    carrot_until: int = -1
    disorientato_fino: int = 0
    inappetente_fino: int = 0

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
class Tornado:
    x: int
    y: int
    direzione: tuple[int, int]
    larghezza: int
    tick_rimasti: int
    ferma_al_lago: bool
    celle_colpite: set[tuple[int, int]] = field(default_factory=set)
    area_limite: frozenset[tuple[int, int]] | None = None


@dataclass(frozen=True)
class TrattoTornado:
    inizio: tuple[float, float]
    fine: tuple[float, float]
    larghezza: int


@dataclass(frozen=True, eq=False)
class ImpattoMeteora:
    x: int
    y: int
    diametro: int

    @property
    def centro(self) -> tuple[float, float]:
        return self.x + 0.5, self.y + 0.5


@dataclass
class MeteoraInVolo:
    impatto: ImpattoMeteora
    area: set[tuple[int, int]]
    durata_fuoco: int
    evita_acqua: bool
    millisecondi_rimasti: int = METEORA_VOLO_MS


@dataclass(frozen=True)
class OndataEpidemia:
    tick: int
    regione: str
    gravita: str
    risparmia_letargo: bool
    area_limite: frozenset[tuple[int, int]] | None
    effetto: str
    durata_tick: int
    rimanenti: int = 1


@dataclass
class BucoNero:
    centro: tuple[int, int]
    area: frozenset[tuple[int, int]]
    fine: int


@dataclass
class World:
    seed: int = 42
    survival: bool = False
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
    # regione -> ultimo passo in cui vale il meteo; dopo torna "normale"
    meteo_fine: dict[str, int] = field(init=False, default_factory=dict)
    siccita_fine: dict[tuple[int, int], int] = field(init=False, default_factory=dict)
    ombra: set[tuple[int, int]] = field(init=False, default_factory=set)
    portali: dict[tuple[int, int], tuple[int, int]] = field(init=False, default_factory=dict)
    buchi_neri: list[BucoNero] = field(init=False, default_factory=list)
    colate: list[deque[tuple[int, int]]] = field(init=False, default_factory=list)
    lava_attiva: set[tuple[int, int]] = field(init=False, default_factory=set)
    # celle delle tane (azioni.scava_tane): chi ci sta dentro non consuma cibo
    tane: set[tuple[int, int]] = field(init=False, default_factory=set)
    # carote sulla mappa (azioni.nascono_carote): rare, chi ne mangia una salta 5 passi di fame
    carote: set[tuple[int, int]] = field(init=False, default_factory=set)
    mountains: tuple[tuple[int, int], ...] = field(init=False, default=())
    wet_tiles: frozenset[tuple[int, int]] = field(init=False, default_factory=frozenset)
    acqua_iniziale: frozenset[tuple[int, int]] = field(init=False, default_factory=frozenset)
    acqua_iniziale_alterata: set[tuple[int, int]] = field(init=False, default_factory=set)
    ghiaccio_fine: dict[tuple[int, int], int] = field(init=False, default_factory=dict)
    fuoco_fine: dict[tuple[int, int], int] = field(init=False, default_factory=dict)
    tornado_attivi: list[Tornado] = field(init=False, default_factory=list)
    scia_tornado: set[tuple[int, int]] = field(init=False, default_factory=set)
    tratti_tornado: list[TrattoTornado] = field(init=False, default_factory=list)
    impatti_meteore: set[tuple[int, int]] = field(init=False, default_factory=set)
    meteore_in_volo: list[MeteoraInVolo] = field(init=False, default_factory=list)
    centri_meteore: deque[ImpattoMeteora] = field(init=False, default_factory=lambda: deque(maxlen=32))
    cooldown_eventi_fine: dict[str, int] = field(init=False, default_factory=dict)
    ondate_epidemia: list[OndataEpidemia] = field(init=False, default_factory=list)
    ultima_ondata: tuple[int, str, int] | None = field(init=False, default=None)
    ultimo_effetto_epidemia: str = field(init=False, default="letale")
    last_restore_day: int | None = field(init=False, default=None)
    epidemic_region: str | None = field(init=False, default=None)
    last_epidemic: tuple[int, str, int] | None = field(init=False, default=None)
    next_id: int = field(init=False, default=1, repr=False)

    def __post_init__(self):
        self.rng = Random(self.seed)
        if self.survival:
            candidates = self.make_survival_map()
        else:
            self.tiles = [[Terrain.TALL_GRASS] * self.width for _ in range(self.height)]
            candidates = [(x, y) for y in range(self.height) for x in range(self.width)]
        self.rabbits = []
        for _ in range(INITIAL_RABBITS):
            x, y = self.rng.choice(candidates)
            self.rabbits.append(self.new_rabbit(x, y))
            candidates = [
                (cx, cy) for cx, cy in candidates
                if abs(x - cx) + abs(y - cy) >= INITIAL_DISTANCE
            ]

    def make_survival_map(self) -> list[tuple[int, int]]:
        self.tiles = [[Terrain.TALL_GRASS] * self.width for _ in range(self.height)]

        barren_patches = tuple(tuple(in_scala(v) for v in patch) for patch in (
            (14, 18, 8, 5), (113, 24, 7, 9), (64, 42, 18, 2),
            (20, 91, 12, 6), (99, 99, 11, 6), (42, 112, 7, 4),
        ))
        for cx, cy, rx, ry in barren_patches:
            for y in range(cy - ry, cy + ry + 1):
                for x in range(cx - rx, cx + rx + 1):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                        self.tiles[y][x] = Terrain.BARREN

        cx, cy = self.width // 2, self.height // 2
        wet_shore = set()
        acqua = set()
        lago_x, lago_y, riva_x, riva_y = in_scala(12), in_scala(8), in_scala(17), in_scala(12)
        for y in range(cy - riva_y, cy + riva_y + 1):
            for x in range(cx - riva_x, cx + riva_x + 1):
                dx, dy = x - cx, y - cy
                if (dx / lago_x) ** 2 + (dy / lago_y) ** 2 <= 1:
                    self.tiles[y][x] = Terrain.WATER
                    acqua.add((x, y))
                elif (dx / riva_x) ** 2 + (dy / riva_y) ** 2 <= 1:
                    wet_shore.add((x, y))
        self.wet_tiles = frozenset(wet_shore)
        self.acqua_iniziale = frozenset(acqua)

        pasture_left = (self.width - STARTING_PASTURE_WIDTH) // 2
        pasture = [
            (x, y)
            for y in range(STARTING_PASTURE_TOP, STARTING_PASTURE_TOP + STARTING_PASTURE_HEIGHT)
            for x in range(pasture_left, pasture_left + STARTING_PASTURE_WIDTH)
        ]
        for x, y in pasture:
            self.tiles[y][x] = Terrain.SHORT_GRASS
        self.mountains = MOUNTAIN_ORIGINS
        for left, top in self.mountains:
            for dy, row in enumerate(MOUNTAIN_MASK):
                for dx, cell in enumerate(row):
                    if cell == "#":
                        self.tiles[top + dy][left + dx] = Terrain.MOUNTAIN
        return pasture

    @property
    def day(self) -> int:
        return self.tick // TICKS_PER_DAY

    @property
    def epidemic_day(self) -> int:
        return (self.day - EPIDEMIC_FIRST_DAY) % EPIDEMIC_INTERVAL

    @property
    def season_index(self) -> int:
        return self.day // SEASON_DAYS % len(SEASONS)

    @property
    def days_until_season(self) -> int:
        """Giorni al prossimo cambio di stagione."""
        return SEASON_DAYS - self.day % SEASON_DAYS

    @property
    def season(self) -> str | None:
        return SEASONS[self.season_index] if self.survival else None

    @property
    def next_season(self) -> str | None:
        return SEASONS[(self.season_index + 1) % len(SEASONS)] if self.survival else None

    @property
    def season_factor(self) -> float:
        return SEASON_GROWTH[self.season_index] if self.survival else 1.0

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

    def set_water(self, x: int, y: int) -> bool:
        """Allaga la cella e restituisce True se è stata creata nuova acqua."""
        if not self.in_bounds(x, y):
            raise ValueError("Cella fuori dalla mappa.")
        terrain = self.tiles[y][x]
        if terrain is Terrain.MOUNTAIN:
            return False
        cella = (x, y)
        created = terrain is not Terrain.WATER
        if created:
            self.tiles[y][x] = Terrain.WATER
            self.terrain_version += 1
        self.ghiaccio_fine.pop(cella, None)
        self.fuoco_fine.pop(cella, None)
        self.acqua_iniziale_alterata.discard(cella)
        survivors = []
        for rabbit in self.rabbits:
            if rabbit.position == cella:
                self.record_death(rabbit, DeathCause.DROWNING)
            else:
                survivors.append(rabbit)
        self.rabbits = survivors
        return created

    def record_death(self, rabbit: Rabbit, cause: DeathCause):
        self.deaths[cause] += 1
        logger.info("tick %d · coniglio %d · morte per %s", self.tick, rabbit.id, cause.value)

    def dies_of_old_age(self, rabbit: Rabbit) -> bool:
        if rabbit.age(self.tick) % TICKS_PER_DAY != 0:
            return False
        risk = old_age_risk(rabbit.life_day(self.tick))
        return risk > 0 and self.rng.random() < risk / 100

    def regrow_grass(self):
        # Import locale perché le azioni usano i tipi del motore.
        from azioni import ricrescita_del_giorno
        ricrescita_del_giorno(self)

    def update_survival_events(self):
        from azioni import catastrofe, regione_di

        epidemic_day = self.epidemic_day
        if epidemic_day == EPIDEMIC_INTERVAL - 1 and self.rabbits:
            regions = Counter(regione_di(*rabbit.position, self.width) for rabbit in self.rabbits)
            self.epidemic_region = max(regions, key=regions.get)
        elif epidemic_day == 0 and self.epidemic_region is not None:
            region = self.epidemic_region
            deaths = catastrofe(self, "epidemia", region)["morti"]
            self.last_epidemic = (self.day, region, len(deaths))
            self.epidemic_region = None

    def is_free(self, x: int, y: int, occupied: set[tuple[int, int]] | frozenset[tuple[int, int]]) -> bool:
        return (
            self.in_bounds(x, y)
            and (x, y) not in occupied
            and self.tiles[y][x] not in (Terrain.WATER, Terrain.ICE, Terrain.MOUNTAIN, Terrain.CHASM)
        )

    def try_move(self, rabbit: Rabbit, occupied: set[tuple[int, int]], direction: int,
                 distance: int) -> bool:
        start = rabbit.position
        for offset in range(len(DIRECTIONS)):
            dx, dy = DIRECTIONS[(direction + offset) % len(DIRECTIONS)]
            x, y = rabbit.x + dx, rabbit.y + dy
            if not self.is_free(x, y, occupied):
                continue
            # il salto continua finché la cella dopo è libera; si ferma sull'ingresso di un portale
            for _ in range(distance - 1):
                if (x, y) in self.portali or not self.is_free(x + dx, y + dy, occupied):
                    break
                x, y = x + dx, y + dy
            self.sposta_coniglio(rabbit, (x, y), occupied)
            logger.info("tick %d · coniglio %d · movimento %s → %s", self.tick, rabbit.id,
                        start, rabbit.position)
            return True
        return False

    def sposta_coniglio(self, rabbit, cella, occupied):
        partenza = rabbit.position
        uscita = self.portali.get(cella)
        if uscita is not None and uscita != partenza and self.is_free(*uscita, occupied):
            cella = uscita
        occupied.remove(partenza)
        rabbit.x, rabbit.y = cella
        occupied.add(cella)

    def direction_toward_grass(self, rabbit: Rabbit,
                               occupied: set[tuple[int, int]]) -> tuple[int, int] | None:
        """Direzione e distanza verso la cella d'erba alta più vicina.

        Cerca in ampiezza sulle quattro direzioni, evitando acqua, montagne, bordi e celle
        occupate. Restituisce (direzione, distanza) oppure None se non esiste
        erba raggiungibile. La cella del coniglio non è mai un bersaglio.
        """
        start = rabbit.position
        queue = deque([start])
        first_step: dict[tuple[int, int], int] = {}
        distance = {start: 0}
        while queue:
            x, y = queue.popleft()
            for index, (dx, dy) in enumerate(DIRECTIONS):
                nx, ny = x + dx, y + dy
                if (nx, ny) in distance or not self.is_free(nx, ny, occupied):
                    continue
                distance[(nx, ny)] = distance[(x, y)] + 1
                first_step[(nx, ny)] = first_step.get((x, y), index)
                if self.tiles[ny][nx] is Terrain.TALL_GRASS:
                    return first_step[(nx, ny)], distance[(nx, ny)]
                queue.append((nx, ny))
        return None

    def daytime_actions(self, active: list[Rabbit], occupied: set[tuple[int, int]]):
        self.rng.shuffle(active)
        blocked = []
        winter_burrows = self.season == "Inverno" and bool(self.tane)
        neighbours = self.neighbours(active) if self.survival else {}
        for rabbit in active:
            disorientato = self.tick < rabbit.disorientato_fino
            puo_mangiare = self.tick >= rabbit.inappetente_fino
            count, away = neighbours.get(rabbit.id, (None, None))
            # nella sfida un adulto fertile senza vicini cerca di partorire: mangia e cerca erba
            breeder = (count == 0 and MATURE_AGE <= rabbit.age(self.tick) < REPRODUCTION_END_AGE)
            # in un gruppo numeroso chi non ha troppa fame se ne va invece di mangiare
            crowded = count is not None and count >= CROWD_LIMIT and rabbit.food >= BURROW_HUNGER
            if winter_burrows and rabbit.position in self.tane and not disorientato:
                continue   # d'inverno chi è nella tana ci resta fino alla primavera
            if puo_mangiare and rabbit.position in self.carote:
                from azioni import mangia_carota
                mangia_carota(self, rabbit)
                continue
            can_eat = (
                puo_mangiare and self.tiles[rabbit.y][rabbit.x] is Terrain.TALL_GRASS
                and (rabbit.last_meal is None or self.tick - rabbit.last_meal >= 2)
            )
            wanders = self.survival and rabbit.food >= HUNGRY_FOOD and not breeder
            if wanders:   # chi gira non si ferma a ogni ciuffo: mangia solo sotto WANDER_EAT_BELOW
                can_eat = can_eat and rabbit.food < WANDER_EAT_BELOW
            can_eat = can_eat and not crowded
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
            if disorientato:
                self.try_move(rabbit, occupied, self.rng.randrange(len(DIRECTIONS)), 1)
                continue
            age = rabbit.age(self.tick)
            if self.survival:   # nella sfida un adulto salta da 1 a 3 celle
                distance = self.rng.randint(1, WANDER_MAX_JUMP) if age >= MATURE_AGE else 1
            else:               # fuori dalla sfida, 1 o 2 celle solo nei giorni 3-5
                distance = self.rng.randint(1, 2) if MATURE_AGE <= age < END_OF_LONG_MOVES else 1
            carrot = self.direction_toward_carrot(rabbit, occupied) if puo_mangiare else None
            if carrot is not None:   # se può, corre verso la carota più vicina
                direction, carrot_distance = carrot
                step = min(distance, carrot_distance)
                if not self.try_move(rabbit, occupied, direction, step):
                    blocked.append((rabbit, direction, step))
                continue
            hungry = rabbit.food < BURROW_HUNGER
            burrow = self.direction_toward_burrow(rabbit, occupied) if winter_burrows and hungry else None
            if burrow is not None:   # d'inverno chi ha fame va verso la tana libera più vicina
                direction, burrow_distance = burrow
                step = min(2, burrow_distance)
                if not self.try_move(rabbit, occupied, direction, step):
                    blocked.append((rabbit, direction, step))
                continue
            direction = self.dispersal_direction(rabbit, age)
            if direction is not None:
                if not self.try_move(rabbit, occupied, direction, 2):
                    blocked.append((rabbit, direction, 2))
                continue
            if crowded:   # si allontana dal centro dei vicini
                if not self.try_move(rabbit, occupied, away, distance):
                    blocked.append((rabbit, away, distance))
                continue
            if self.survival and rabbit.food >= HUNGRY_FOOD and not breeder:
                if rabbit.wander is None or self.rng.random() < WANDER_TURN:
                    rabbit.wander = self.wander_direction(rabbit)
                jump = self.rng.randint(1, WANDER_MAX_JUMP)
                if not self.try_move(rabbit, occupied, rabbit.wander, jump):
                    rabbit.wander = None   # bloccato: al prossimo passo un'altra direzione
                continue
            target = self.direction_toward_grass(rabbit, occupied)
            if target is None:
                direction = self.rng.randrange(len(DIRECTIONS))
            else:
                direction, target_distance = target
                distance = min(distance, target_distance)
            if not self.try_move(rabbit, occupied, direction, distance):
                blocked.append((rabbit, direction, distance))

        for rabbit, direction, distance in blocked:
            self.try_move(rabbit, occupied, direction, distance)

    def direction_toward_burrow(self, rabbit: Rabbit,
                                occupied: set[tuple[int, int]]) -> tuple[int, int] | None:
        """Direzione e distanza verso la cella di tana libera più vicina, entro
        BURROW_SEARCH passi. Stessa ricerca in ampiezza dell'erba; None se non
        c'è una tana libera raggiungibile."""
        return self.direction_toward(rabbit, occupied, self.tane, BURROW_SEARCH)

    def direction_toward_carrot(self, rabbit: Rabbit,
                                occupied: set[tuple[int, int]]) -> tuple[int, int] | None:
        """Direzione e distanza verso la carota più vicina, entro CARROT_SEARCH
        passi; None se non ce n'è una raggiungibile."""
        x, y = rabbit.position
        if not any(abs(cx - x) + abs(cy - y) <= CARROT_SEARCH for cx, cy in self.carote):
            return None   # nessuna carota abbastanza vicina: si evita la ricerca
        return self.direction_toward(rabbit, occupied, self.carote, CARROT_SEARCH)

    def direction_toward(self, rabbit: Rabbit, occupied: set[tuple[int, int]],
                         targets, limit: int) -> tuple[int, int] | None:
        """Direzione e distanza verso la cella di targets più vicina, entro
        limit passi, con la ricerca in ampiezza sulle quattro direzioni."""
        start = rabbit.position
        queue = deque([start])
        first_step: dict[tuple[int, int], int] = {}
        distance = {start: 0}
        while queue:
            x, y = queue.popleft()
            if distance[(x, y)] >= limit:
                continue
            for index, (dx, dy) in enumerate(DIRECTIONS):
                nx, ny = x + dx, y + dy
                if (nx, ny) in distance or not self.is_free(nx, ny, occupied):
                    continue
                distance[(nx, ny)] = distance[(x, y)] + 1
                first_step[(nx, ny)] = first_step.get((x, y), index)
                if (nx, ny) in targets:
                    return first_step[(nx, ny)], distance[(nx, ny)]
                queue.append((nx, ny))
        return None

    def dispersal_direction(self, rabbit: Rabbit, age: int) -> int | None:
        """Nella sfida, la direzione in cui un giovane si allontana dalla colonia.

        Al primo passo da adulto (giorno 3) il coniglio decide una volta sola:
        con probabilità DISPERSAL_CHANCE parte verso la zona meno affollata
        (crowd_free_direction) e fino al giorno 5 cammina in quella direzione,
        2 celle a passo, invece di cercare l'erba più vicina. Se il cibo scende sotto DISPERSAL_MIN_FOOD torna a cercare
        erba. Restituisce None quando il coniglio non si sta disperdendo.
        """
        if not self.survival or not MATURE_AGE <= age < END_OF_LONG_MOVES:
            return None
        if self.season == "Inverno":
            return None
        if rabbit.dispersal is None:
            leaves = self.rng.random() < DISPERSAL_CHANCE
            rabbit.dispersal = self.crowd_free_direction(rabbit) if leaves else -1
        if rabbit.dispersal < 0 or rabbit.food < DISPERSAL_MIN_FOOD:
            return None
        return rabbit.dispersal

    def neighbours(self, rabbits: list[Rabbit]) -> dict[int, tuple[int, int]]:
        """Per ogni coniglio: quanti altri stanno entro NEIGHBOUR_RADIUS celle
        (in orizzontale e in verticale) e la direzione che lo allontana dal
        loro centro. Usa una griglia di caselle per non confrontare tutte le coppie."""
        size = NEIGHBOUR_RADIUS
        buckets: dict[tuple[int, int], list[Rabbit]] = {}
        for rabbit in rabbits:
            buckets.setdefault((rabbit.x // size, rabbit.y // size), []).append(rabbit)
        result = {}
        for rabbit in rabbits:
            bx, by = rabbit.x // size, rabbit.y // size
            count = sum_dx = sum_dy = 0
            for cx in (bx - 1, bx, bx + 1):
                for cy in (by - 1, by, by + 1):
                    for other in buckets.get((cx, cy), ()):
                        dx, dy = other.x - rabbit.x, other.y - rabbit.y
                        if other is not rabbit and abs(dx) <= size and abs(dy) <= size:
                            count += 1
                            sum_dx += dx
                            sum_dy += dy
            if sum_dx == sum_dy == 0:
                away = self.rng.randrange(len(DIRECTIONS))
            elif abs(sum_dx) >= abs(sum_dy):
                away = 3 if sum_dx > 0 else 1      # i vicini sono a est: va a ovest, e viceversa
            else:
                away = 0 if sum_dy > 0 else 2      # i vicini sono a sud: va a nord, e viceversa
            result[rabbit.id] = (count, away)
        return result

    def wander_direction(self, rabbit: Rabbit) -> int:
        """La nuova direzione di chi gira: di solito (WANDER_TO_EMPTY) verso la
        zona meno affollata, così la colonia si allarga sulla mappa; se no a caso."""
        if self.rng.random() < WANDER_TO_EMPTY:
            return self.crowd_free_direction(rabbit)
        return self.rng.randrange(len(DIRECTIONS))

    def crowd_free_direction(self, rabbit: Rabbit) -> int:
        """La direzione che, DISPERSAL_REACH celle più in là, porta nella
        regione con meno conigli. A parità si sceglie a caso."""
        from azioni import regione_di

        population = Counter(regione_di(r.x, r.y, self.width) for r in self.rabbits)
        last = self.width - 1
        scores = []
        for index, (dx, dy) in enumerate(DIRECTIONS):
            x = min(last, max(0, rabbit.x + dx * DISPERSAL_REACH))
            y = min(last, max(0, rabbit.y + dy * DISPERSAL_REACH))
            scores.append((population[regione_di(x, y, self.width)], self.rng.random(), index))
        return min(scores)[2]

    def reproduce(self, parents: list[Rabbit], occupied: set[tuple[int, int]]) -> list[Rabbit]:
        newborns = []
        for rabbit in sorted(parents, key=lambda animal: animal.id):
            spaces = [(rabbit.x + dx, rabbit.y + dy) for dx, dy in DIRECTIONS]
            free = [(x, y) for x, y in spaces if self.is_free(x, y, occupied)]
            if free:
                # nella sfida un parto è una cucciolata da 1 a LITTER_MAX, finché ci sono celle libere
                litter = self.rng.randint(1, LITTER_MAX) if self.survival else 1
                cells = self.rng.sample(free, min(litter, len(free)))
                for cell in cells:
                    child = self.new_rabbit(*cell)
                    newborns.append(child)
                    occupied.add(child.position)
                    logger.info("tick %d · coniglio %d · nascita del coniglio %d in %s",
                                self.tick, rabbit.id, child.id, child.position)
                rabbit.food -= BIRTH_FOOD_COST + LITTER_EXTRA_COST * (len(cells) - 1)
                rabbit.movement_blocked_until = (self.tick // TICKS_PER_DAY + 1) * TICKS_PER_DAY
        self.births += len(newborns)
        return newborns

    def expire_weather(self):
        """Le regioni il cui meteo è durato WEATHER_DAYS giorni tornano normali."""
        for region, last_tick in list(self.meteo_fine.items()):
            if self.tick > last_tick:
                self.meteo[region] = "normale"
                del self.meteo_fine[region]
                logger.info("tick %d · meteo di nuovo normale a %s", self.tick, region)
        for cella, fine in list(self.siccita_fine.items()):
            if self.tick > fine:
                del self.siccita_fine[cella]

    def step(self, *, avanza_meteore=True):
        from azioni import aggiorna_eventi, aggiorna_meteore, chiudi_buchi_neri, colpisci_conigli, consumo_fame

        if self.finished:
            return

        self.tick += 1
        self.expire_weather()
        aggiorna_eventi(self)
        if avanza_meteore:
            aggiorna_meteore(self, METEORA_VOLO_MS)
        dawn = self.tick % TICKS_PER_DAY == 0
        if self.survival and dawn:
            self.update_survival_events()
        check_illness = self.tick == 1 or dawn
        illness_survivors = []
        for rabbit in self.rabbits:
            if self.tiles[rabbit.y][rabbit.x] is Terrain.WATER:
                self.record_death(rabbit, DeathCause.DROWNING)
            elif check_illness and self.rng.random() < ILLNESS_RISK / 100:
                self.record_death(rabbit, DeathCause.ILLNESS)
            else:
                illness_survivors.append(rabbit)

        active = []
        for rabbit in illness_survivors:
            if self.dies_of_old_age(rabbit):
                self.record_death(rabbit, DeathCause.OLD_AGE)
            else:
                active.append(rabbit)
        if dawn:
            self.regrow_grass()

        occupied = {rabbit.position for rabbit in active}
        if self.daylight:
            self.daytime_actions(active, occupied)
        else:
            for rabbit in active:
                if self.tick < rabbit.disorientato_fino and self.tick >= rabbit.movement_blocked_until:
                    self.try_move(rabbit, occupied, self.rng.randrange(len(DIRECTIONS)), 1)

        parents = [
            rabbit for rabbit in active
            # nella tana si partorisce anche senza un pasto: basta il cibo che si ha
            if (rabbit.last_meal == self.tick or rabbit.position in self.tane)
            and rabbit.food >= BIRTH_MIN_FOOD
            and MATURE_AGE <= rabbit.age(self.tick) < REPRODUCTION_END_AGE
        ]
        newborns = self.reproduce(parents, occupied)

        survivors = []
        fine_giornata = self.tick % TICKS_PER_DAY == 0
        for rabbit in active:
            if fine_giornata:   # il cibo si consuma una volta al giorno, alla fine
                if rabbit.food == 0:   # a 0 dalla fine del giorno prima e non ha mangiato
                    self.record_death(rabbit, DeathCause.HUNGER)
                    continue
                rabbit.food = max(0, rabbit.food - consumo_fame(self, rabbit))
            survivors.append(rabbit)
        self.rabbits = survivors + newborns
        colpisci_conigli(self, self.fuoco_fine, DeathCause.FIRE)
        if self.lava_attiva:
            colpisci_conigli(self, self.lava_attiva, DeathCause.LAVA)
        if self.buchi_neri:
            chiudi_buchi_neri(self)
