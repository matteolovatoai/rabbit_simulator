import logging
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
BURROW_HUNGER = 50          # d'inverno va nella tana chi ha meno di 50 di cibo
# nella sfida i conigli seguono tre spinte: scappare dall'inverno, mangiare, girare
WINTER_ESCAPE_DAYS = 3      # si scappa anche quando l'inverno arriva entro 3 giorni
HUNGRY_FOOD = 90            # sotto 90 di cibo si va verso l'erba più vicina; sopra si gira o si scappa
WANDER_TURN = 0.2           # chi gira cambia direzione con probabilità 20% a passo
SEASON_PREFERENCE = {"Primavera": 3, "Estate": 2, "Autunno": 1, None: 1, "Inverno": 0}
REPRODUCTION_END_AGE = 7 * TICKS_PER_DAY
ILLNESS_RISK = 2
OLD_AGE_DAY = 16
MAP_SIZE = 128
INITIAL_RABBITS = 5
INITIAL_DISTANCE = 10
STARTING_PASTURE_WIDTH = 42
STARTING_PASTURE_HEIGHT = 18
STARTING_PASTURE_TOP = 18
# Posizioni scelte una volta sola, indipendenti dal seme della partita.
MOUNTAIN_ORIGINS = ((13, 43), (88, 36), (55, 87))
# Sagoma dello sprite trasparente ridotta alla risoluzione delle celle.
MOUNTAIN_MASK = (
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
MOUNTAIN_SIZE = (len(MOUNTAIN_MASK[0]), len(MOUNTAIN_MASK))
GRASS_REGROWTH = 5
REGIONS = ("nord", "sud", "ovest", "est", "centro")
GRASS_WEATHER_MULTIPLIER = {"normale": 1.0, "pioggia": 2.0, "siccita": 0.3, "inverno": 0.0}
WEATHER_DAYS = 5   # un meteo diverso da "normale" dura 5 giorni, poi torna normale
SEASON_DAYS = 15
SEASONS = ("Autunno", "Inverno", "Primavera", "Estate")
SEASON_GROWTH = (1.0, 0.2, 2.0, 0.6)
# nella sfida ogni regione esterna ha la sua stagione; ogni 15 giorni le stagioni
# ruotano in senso orario (nord -> est -> sud -> ovest). Il centro non ha stagione.
# stagione iniziale di ogni regione (indice in SEASONS): così ogni stagione si sposta
# in senso orario e in ogni regione le stagioni si susseguono nell'ordine giusto
SEASON_START = {"nord": 0, "est": 3, "sud": 2, "ovest": 1}   # Autunno, Estate, Primavera, Inverno
SEASON_REGIONS = tuple(SEASON_START)
WINTER_START_DAY = 2
SPRING_START_DAY = WINTER_START_DAY + SEASON_DAYS
EPIDEMIC_INTERVAL = 20
METEORA_VOLO_MS = 900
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


def old_age_risk(life_day: int) -> int:
    return min(99, 10 * max(0, life_day - OLD_AGE_DAY + 1))


class Terrain(Enum):
    SHORT_GRASS = "erba bassa"
    TALL_GRASS = "erba alta"
    WATER = "acqua"
    ICE = "ghiaccio"
    BARREN = "terra sterile"
    MOUNTAIN = "montagna"


class DeathCause(Enum):
    HUNGER = "fame"
    ILLNESS = "malattia"
    OLD_AGE = "vecchiaia"
    DROWNING = "annegamento"
    EPIDEMIC = "epidemia"
    FIRE = "fuoco"
    TORNADO = "tornado"
    METEOR = "meteore"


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
        offset = 0.5 if self.diametro % 2 else 1.0
        return self.x + offset, self.y + offset


@dataclass
class MeteoraInVolo:
    impatto: ImpattoMeteora
    area: set[tuple[int, int]]
    durata_fuoco: int
    evita_acqua: bool
    millisecondi_rimasti: int = METEORA_VOLO_MS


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
    ondate_epidemia: list[tuple[int, str, str, bool]] = field(init=False, default_factory=list)
    ultima_ondata: tuple[int, str, int] | None = field(init=False, default=None)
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

        barren_patches = (
            (14, 18, 8, 5), (113, 24, 7, 9), (64, 42, 18, 2),
            (20, 91, 12, 6), (99, 99, 11, 6), (42, 112, 7, 4),
        )
        for cx, cy, rx, ry in barren_patches:
            for y in range(cy - ry, cy + ry + 1):
                for x in range(cx - rx, cx + rx + 1):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                        self.tiles[y][x] = Terrain.BARREN

        cx, cy = self.width // 2, self.height // 2
        wet_shore = set()
        acqua = set()
        for y in range(cy - 12, cy + 13):
            for x in range(cx - 17, cx + 18):
                dx, dy = x - cx, y - cy
                if (dx / 12) ** 2 + (dy / 8) ** 2 <= 1:
                    self.tiles[y][x] = Terrain.WATER
                    acqua.add((x, y))
                elif (dx / 17) ** 2 + (dy / 12) ** 2 <= 1:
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
    def season_day(self) -> int:
        return self.day + SEASON_DAYS - WINTER_START_DAY

    @property
    def season_rotation(self) -> int:
        """Quante volte le stagioni hanno ruotato (una ogni SEASON_DAYS giorni)."""
        return self.day // SEASON_DAYS

    @property
    def days_until_season(self) -> int:
        """Giorni alla prossima rotazione delle stagioni."""
        return SEASON_DAYS - self.day % SEASON_DAYS

    def season_of(self, region: str, rotation: int | None = None) -> str | None:
        """La stagione di una regione (None al centro e fuori dalla sfida)."""
        if not self.survival or region not in SEASON_REGIONS:
            return None
        rotation = self.season_rotation if rotation is None else rotation
        return SEASONS[(SEASON_START[region] + rotation) % len(SEASONS)]

    def next_season_of(self, region: str) -> str | None:
        return self.season_of(region, self.season_rotation + 1)

    def season_factor(self, region: str) -> float:
        """Il fattore di ricrescita dell'erba della stagione della regione."""
        season = self.season_of(region)
        return 1.0 if season is None else SEASON_GROWTH[SEASONS.index(season)]

    def winter_at(self, x: int, y: int) -> bool:
        from azioni import regione_di
        return self.season_of(regione_di(x, y, self.width)) == "Inverno"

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
        created = terrain is not Terrain.WATER
        if created:
            self.tiles[y][x] = Terrain.WATER
            self.terrain_version += 1
        self.ghiaccio_fine.pop((x, y), None)
        self.acqua_iniziale_alterata.discard((x, y))
        self.fuoco_fine.pop((x, y), None)
        survivors = []
        for rabbit in self.rabbits:
            if rabbit.position == (x, y):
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

        epidemic_day = self.season_day % EPIDEMIC_INTERVAL
        if epidemic_day == EPIDEMIC_INTERVAL - 1 and self.rabbits:
            regions = Counter(regione_di(*rabbit.position, self.width) for rabbit in self.rabbits)
            self.epidemic_region = max(regions, key=regions.get)
        elif epidemic_day == 0 and self.epidemic_region is not None:
            region = self.epidemic_region
            deaths = catastrofe(self, "epidemia", region)["morti"]
            self.last_epidemic = (self.day, region, len(deaths))
            self.epidemic_region = None

    def is_free(self, x: int, y: int, occupied: set[tuple[int, int]]) -> bool:
        return (
            self.in_bounds(x, y)
            and (x, y) not in occupied
            and self.tiles[y][x] not in (Terrain.WATER, Terrain.ICE, Terrain.MOUNTAIN)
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
        burrows = self.survival and bool(self.tane)
        for rabbit in active:
            winter_burrows = burrows and self.winter_at(rabbit.x, rabbit.y)
            if winter_burrows and rabbit.position in self.tane:
                continue   # d'inverno chi è nella tana ci resta fino alla primavera
            if rabbit.position in self.carote:   # una carota si mangia prima dell'erba
                from azioni import mangia_carota
                mangia_carota(self, rabbit)
                continue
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
            age = rabbit.age(self.tick)
            distance = self.rng.randint(1, 2) if MATURE_AGE <= age < END_OF_LONG_MOVES else 1
            hungry = rabbit.food < BURROW_HUNGER
            burrow = self.direction_toward_burrow(rabbit, occupied) if winter_burrows and hungry else None
            if burrow is not None:   # d'inverno chi ha fame va verso la tana libera più vicina
                direction, burrow_distance = burrow
                step = min(2, burrow_distance)
                if not self.try_move(rabbit, occupied, direction, step):
                    blocked.append((rabbit, direction, step))
                continue
            # spinta 1: scappare dall'inverno, solo da sazi (chi ha fame mangia o va in tana)
            if self.survival and rabbit.food >= HUNGRY_FOOD and self.winter_coming(rabbit.x, rabbit.y):
                direction = self.escape_direction(rabbit)
                if direction is not None:
                    if not self.try_move(rabbit, occupied, direction, 2):
                        blocked.append((rabbit, direction, 2))
                    continue
            direction = self.dispersal_direction(rabbit, age)
            if direction is not None:
                if not self.try_move(rabbit, occupied, direction, 2):
                    blocked.append((rabbit, direction, 2))
                continue
            if self.survival and rabbit.food >= HUNGRY_FOOD:   # spinta 3: sazio, gira
                if rabbit.wander is None or self.rng.random() < WANDER_TURN:
                    rabbit.wander = self.rng.randrange(len(DIRECTIONS))
                if not self.try_move(rabbit, occupied, rabbit.wander, 1):
                    rabbit.wander = None   # bloccato: al prossimo passo un'altra direzione
                continue
            target = self.direction_toward_grass(rabbit, occupied)   # spinta 2: mangiare
            if target is None:
                direction = self.rng.randrange(len(DIRECTIONS))
            else:
                direction, target_distance = target
                distance = min(distance, target_distance)
            if not self.try_move(rabbit, occupied, direction, distance):
                blocked.append((rabbit, direction, distance))

        for rabbit, direction, distance in blocked:
            self.try_move(rabbit, occupied, direction, distance)

    def winter_coming(self, x: int, y: int) -> bool:
        """True se nella regione della cella è inverno o arriva entro WINTER_ESCAPE_DAYS giorni."""
        from azioni import regione_di

        region = regione_di(x, y, self.width)
        return self.season_of(region) == "Inverno" or (
            self.next_season_of(region) == "Inverno" and self.days_until_season <= WINTER_ESCAPE_DAYS)

    def escape_direction(self, rabbit: Rabbit) -> int | None:
        """La direzione verso il centro della regione con la stagione migliore
        (primavera, estate, autunno o centro, inverno; una regione dove l'inverno
        arriva entro WINTER_ESCAPE_DAYS giorni vale come inverno). A parità, la
        regione più vicina. Si va lungo l'asse con più distanza. None se nessuna
        regione è migliore di quella del coniglio."""
        from azioni import celle_per_regione, regione_di

        def score(region: str) -> int:
            if self.season_of(region) == "Inverno" or (
                    self.next_season_of(region) == "Inverno" and self.days_until_season <= WINTER_ESCAPE_DAYS):
                return 0
            return SEASON_PREFERENCE[self.season_of(region)]

        here = regione_di(rabbit.x, rabbit.y, self.width)
        centres = {}
        for region, cells in celle_per_regione(self.width).items():
            centres[region] = (sum(x for x, _ in cells) / len(cells), sum(y for _, y in cells) / len(cells))
        best = max((r for r in centres if r != here),
                   key=lambda r: (score(r), -abs(centres[r][0] - rabbit.x) - abs(centres[r][1] - rabbit.y)))
        if score(best) <= score(here):
            return None
        dx, dy = centres[best][0] - rabbit.x, centres[best][1] - rabbit.y
        if abs(dx) >= abs(dy):
            return 1 if dx > 0 else 3   # est o ovest
        return 2 if dy > 0 else 0       # sud o nord

    def direction_toward_burrow(self, rabbit: Rabbit,
                                occupied: set[tuple[int, int]]) -> tuple[int, int] | None:
        """Direzione e distanza verso la cella di tana libera più vicina, entro
        BURROW_SEARCH passi. Stessa ricerca in ampiezza dell'erba; None se non
        c'è una tana libera raggiungibile."""
        start = rabbit.position
        queue = deque([start])
        first_step: dict[tuple[int, int], int] = {}
        distance = {start: 0}
        while queue:
            x, y = queue.popleft()
            if distance[(x, y)] >= BURROW_SEARCH:
                continue
            for index, (dx, dy) in enumerate(DIRECTIONS):
                nx, ny = x + dx, y + dy
                if (nx, ny) in distance or not self.is_free(nx, ny, occupied):
                    continue
                distance[(nx, ny)] = distance[(x, y)] + 1
                first_step[(nx, ny)] = first_step.get((x, y), index)
                if (nx, ny) in self.tane:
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
        if self.winter_at(rabbit.x, rabbit.y):   # d'inverno i giovani restano: fuori non c'è erba
            return None
        if rabbit.dispersal is None:
            leaves = self.rng.random() < DISPERSAL_CHANCE
            rabbit.dispersal = self.crowd_free_direction(rabbit) if leaves else -1
        if rabbit.dispersal < 0 or rabbit.food < DISPERSAL_MIN_FOOD:
            return None
        return rabbit.dispersal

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
                child = self.new_rabbit(*self.rng.choice(free))
                newborns.append(child)
                occupied.add(child.position)
                rabbit.food -= BIRTH_FOOD_COST
                rabbit.movement_blocked_until = (self.tick // TICKS_PER_DAY + 1) * TICKS_PER_DAY
                logger.info("tick %d · coniglio %d · nascita del coniglio %d in %s",
                            self.tick, rabbit.id, child.id, child.position)
        self.births += len(newborns)
        return newborns

    def expire_weather(self):
        """Le regioni il cui meteo è durato WEATHER_DAYS giorni tornano normali."""
        for region, last_tick in list(self.meteo_fine.items()):
            if self.tick > last_tick:
                self.meteo[region] = "normale"
                del self.meteo_fine[region]
                logger.info("tick %d · meteo di nuovo normale a %s", self.tick, region)

    def step(self, *, avanza_meteore=True):
        from azioni import aggiorna_eventi, aggiorna_meteore, colpisci_conigli, consumo_fame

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
        starving = {rabbit.id for rabbit in active if rabbit.food == 0}
        if self.daylight:
            self.daytime_actions(active, occupied)

        parents = [
            rabbit for rabbit in active
            # nella tana si partorisce anche senza un pasto: basta il cibo che si ha
            if (rabbit.last_meal == self.tick or rabbit.position in self.tane)
            and rabbit.food >= BIRTH_MIN_FOOD
            and MATURE_AGE <= rabbit.age(self.tick) < REPRODUCTION_END_AGE
        ]
        newborns = self.reproduce(parents, occupied)

        survivors = []
        for rabbit in active:
            rabbit.food = max(0, rabbit.food - consumo_fame(self, rabbit))
            if rabbit.food == 0 and rabbit.id in starving:
                self.record_death(rabbit, DeathCause.HUNGER)
                continue
            survivors.append(rabbit)
        self.rabbits = survivors + newborns
        colpisci_conigli(self, self.fuoco_fine, DeathCause.FIRE)
