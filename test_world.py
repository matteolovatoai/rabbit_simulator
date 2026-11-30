import unittest
from itertools import combinations
from unittest.mock import patch

from azioni import esegui
from baseline import interpreta
from world import HUNGRY_FOOD, MATURE_AGE, DeathCause, Terrain, World, calendar_time


class WorldTests(unittest.TestCase):
    def test_initial_configuration(self):
        world = World()
        self.assertEqual((world.width, world.height, len(world.rabbits)), (128, 128, 5))
        self.assertTrue(all(tile is Terrain.TALL_GRASS for row in world.tiles for tile in row))
        for rabbit in world.rabbits:
            self.assertEqual((rabbit.born_at, rabbit.hunger, rabbit.meals, rabbit.last_meal),
                             (0, 0, 0, None))
        for first, second in combinations(world.rabbits, 2):
            self.assertGreaterEqual(abs(first.x - second.x) + abs(first.y - second.y), 10)

    def test_survival_rabbits_start_in_short_grass_and_head_out_to_feed(self):
        left, right, top, bottom = 43, 85, 18, 36
        pasture = {(x, y) for y in range(top, bottom) for x in range(left, right)}

        def steps_to_edge(rabbit):
            x, y = rabbit.position
            return min(x - left + 1, right - x, y - top + 1, bottom - y)

        for seed in (0, 42, 123):
            with self.subTest(seed=seed):
                world = World(seed, survival=True)
                short_grass = {
                    (x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row)
                    if tile is Terrain.SHORT_GRASS
                }
                self.assertEqual(short_grass, pasture)
                self.assertEqual(len(world.rabbits), 5)
                self.assertTrue(all(rabbit.position in pasture for rabbit in world.rabbits))
                for first, second in combinations(world.rabbits, 2):
                    self.assertGreaterEqual(abs(first.x - second.x) + abs(first.y - second.y), 10)

                initial_distances = {rabbit.id: steps_to_edge(rabbit) for rabbit in world.rabbits}
                for rabbit in world.rabbits:   # chi è sazio gira (HUNGRY_FOOD): qui hanno fame
                    rabbit.food = HUNGRY_FOOD - 1
                with patch.object(world.rng, "random", return_value=0.5):
                    world.step()
                self.assertEqual(len(world.rabbits), 5)
                for rabbit in world.rabbits:
                    self.assertEqual(rabbit.meals, 0)
                    self.assertEqual(steps_to_edge(rabbit), initial_distances[rabbit.id] - 1)

    def test_disease_uses_world_days_and_old_age_uses_individual_days(self):
        self.assertEqual([calendar_time(t) for t in range(8)],
                         [(1, tick) for tick in range(8)])
        for born_at in range(8, 16):
            with self.subTest(born_at=born_at):
                world = World()
                world.tick = born_at
                self.assertEqual(world.daylight, born_at % 8 < 5)
                rabbit = world.new_rabbit(3, 3)
                world.rabbits = [rabbit]
                with (
                    patch.object(world, "daytime_actions"),
                    patch.object(world.rng, "random", return_value=0.99) as roll,
                ):
                    for age in range(1, 217):
                        rabbit.food = 100
                        world.step()
                        self.assertIn(rabbit, world.rabbits)
                        self.assertEqual(rabbit.life_day(world.tick), age // 8 + 1)
                        illness_rolls = world.tick // 8 - born_at // 8
                        old_age_rolls = max(0, age // 8 - 14)
                        self.assertEqual(roll.call_count, illness_rolls + old_age_rolls)
                self.assertEqual(world.deaths[DeathCause.OLD_AGE], 0)
                birth_day, birth_tick = calendar_time(born_at)
                self.assertEqual(calendar_time(world.tick), (birth_day + 27, birth_tick))

    def test_old_age_rises_by_ten_points_from_day_sixteen_and_caps_at_99(self):
        for day, risk in ((15, 0), (16, 10), (17, 20), (24, 90), (25, 99), (26, 99)):
            for roll in (risk - 1, risk) if risk else (0,):
                world = World()
                world.tick = 1
                rabbit = world.new_rabbit(3, 3)
                world.rabbits = [rabbit]
                world.tick = rabbit.born_at + (day - 1) * 8 - 1
                dies = roll < risk
                with (
                    self.subTest(day=day, roll=roll),
                    patch.object(world.rng, "random", return_value=roll / 100),
                    patch.object(world, "daytime_actions") as actions,
                ):
                    world.step()
                    self.assertEqual(world.finished, dies)
                    self.assertEqual(world.deaths[DeathCause.OLD_AGE], int(dies))
                    self.assertEqual(actions.call_args.args[0], [] if dies else [rabbit])

    def test_disease_at_first_tick_and_dawn_has_fixed_two_percent_risk(self):
        for tick in (1, 8, 16):
            for roll, dies in ((0.019, True), (0.02, False)):
                with self.subTest(tick=tick, roll=roll):
                    world = World()
                    rabbit = world.new_rabbit(3, 3)
                    world.rabbits = [rabbit]
                    world.tick = tick - 1
                    with (
                        patch.object(world.rng, "random", return_value=roll) as draw,
                        patch.object(world, "daytime_actions"),
                    ):
                        world.step()
                    draw.assert_called_once_with()
                    self.assertEqual(world.finished, dies)
                    self.assertEqual(world.deaths[DeathCause.ILLNESS], int(dies))

    def test_illness_is_checked_before_old_age_when_they_coincide(self):
        for rolls, cause in (([0.01], DeathCause.ILLNESS), ([0.02, 0.09], DeathCause.OLD_AGE)):
            with self.subTest(cause=cause):
                world = World()
                world.rabbits = [world.new_rabbit(3, 3)]
                world.tick = 119
                with patch.object(world.rng, "random", side_effect=rolls) as draw:
                    world.step()
                self.assertEqual(draw.call_count, len(rolls))
                self.assertTrue(world.finished)
                self.assertEqual(world.deaths, {cause: 1})

    def test_newborn_is_first_checked_for_illness_at_the_next_world_dawn(self):
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 60
        with patch.object(world.rng, "random", return_value=0.99):
            world.step()
        self.assertEqual(world.births, 1)
        _, child = world.rabbits
        self.assertEqual(child.born_at, world.tick)
        world.rabbits = [child]
        with (
            patch.object(world.rng, "random", return_value=0.0) as roll,
            patch.object(world, "daytime_actions"),
        ):
            while world.tick < 23:
                world.step()
                self.assertIn(child, world.rabbits)
            roll.assert_not_called()
            world.step()
            roll.assert_called_once_with()
        self.assertTrue(world.finished)
        self.assertEqual(world.deaths[DeathCause.ILLNESS], 1)

    def test_one_retry_uses_space_freed_by_first_scan(self):
        world, rabbits = self.corridor(2)
        with patch.object(world.rng, "shuffle"), patch.object(world.rng, "randrange", return_value=1):
            world.step()
        self.assertEqual([rabbit.position for rabbit in rabbits], [(2, 1), (3, 1)])
        self.assertEqual([rabbit.food for rabbit in rabbits], [95, 95])

    def test_no_third_scan_when_space_opens_in_second(self):
        world, rabbits = self.corridor(3)
        with patch.object(world.rng, "shuffle"), patch.object(world.rng, "randrange", return_value=1):
            world.step()
        self.assertEqual([rabbit.position for rabbit in rabbits], [(1, 1), (3, 1), (4, 1)])
        self.assertEqual([rabbit.food for rabbit in rabbits], [95, 95, 95])

    def test_two_tile_move_stops_at_first_cell(self):
        world, rabbits = self.corridor(1)
        rabbit = rabbits[0]
        self.assertTrue(world.try_move(rabbit, {rabbit.position}, direction=1, distance=2))
        self.assertEqual(rabbit.position, (2, 1))

    def test_clockwise_movement_never_crosses_occupied_cells(self):
        world = World()
        rabbit = world.new_rabbit(2, 2)
        occupied = {rabbit.position, (2, 1), (4, 2)}
        world.tiles[1][2] = Terrain.TALL_GRASS
        self.assertTrue(world.try_move(rabbit, occupied, direction=0, distance=2))
        self.assertEqual(rabbit.position, (3, 2))
        self.assertEqual(occupied, {(2, 1), (3, 2), (4, 2)})

    def test_eating_before_hunger_and_cannot_eat_twice_in_a_row(self):
        world = World()
        rabbit = world.new_rabbit(1, 1)
        world.rabbits = [rabbit]
        rabbit.food = 10
        world.step()
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (35, 1, 1))
        self.assertIs(world.tiles[1][1], Terrain.SHORT_GRASS)
        world.tiles[1][1] = Terrain.TALL_GRASS
        world.step()
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (30, 1, 1))
        world.tick = 4
        position = rabbit.position
        world.step()
        self.assertEqual((rabbit.position, rabbit.food, rabbit.last_meal), (position, 25, 1))
        self.assertIs(world.tiles[rabbit.y][rabbit.x], Terrain.TALL_GRASS)

    def test_full_food_decides_before_the_five_point_cost(self):
        for roll, expected_meals in [(0.25, 1), (0.75, 0)]:
            world = World()
            rabbit = world.new_rabbit(2, 2)
            world.rabbits = [rabbit]
            with patch.object(world.rng, "random", return_value=roll):
                world.step()
            self.assertEqual((rabbit.food, rabbit.meals), (95, expected_meals))

    def test_birth_requires_fertile_age_and_at_least_ninety_food_after_meal(self):
        for age, food, births, remaining_food in (
            (15, 60, 0, 85),
            (16, 59, 0, 84),
            (16, 60, 1, 45),
            (40, 65, 1, 50),
            (55, 95, 1, 55),
            (56, 60, 0, 85),
        ):
            with self.subTest(age=age, food=food):
                world, parent = self.rabbit_at_next_age(age)
                parent.food = food
                with patch.object(world.rng, "random", return_value=0.99):
                    world.step()
                self.assertEqual(world.births, births)
                self.assertEqual((parent.food, parent.meals), (remaining_food, 1))
                if births:
                    _, child = world.rabbits
                    self.assertEqual((child.born_at, child.food, child.meals),
                                     (world.tick, 100, 0))
                    self.assertEqual(abs(child.x - parent.x) + abs(child.y - parent.y), 1)

    def test_full_rabbit_cannot_reproduce_without_eating_this_tick(self):
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 95
        world.tiles[parent.y][parent.x] = Terrain.SHORT_GRASS
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals), (0, 90, 0))

    def test_parent_can_eat_but_cannot_move_until_next_dawn(self):
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 60
        position = parent.position
        world.step()
        self.assertEqual(world.births, 1)

        world.tiles[parent.y][parent.x] = Terrain.TALL_GRASS
        world.step()
        self.assertEqual((parent.position, parent.meals), (position, 1))
        world.step()
        self.assertEqual((parent.position, parent.meals), (position, 2))

        while world.tick < 23:
            world.step()
        with patch.object(world, "regrow_grass"):
            world.step()
        self.assertNotEqual(parent.position, position)

    def test_maximum_hunger_leaves_one_tick_to_eat(self):
        world, rabbit = self.rabbit_at_next_age(age=16, tick=19)
        rabbit.food = 5
        rabbit.last_meal = 19
        world.step()
        self.assertEqual((rabbit.hunger, world.births), (100, 0))
        self.assertIn(rabbit, world.rabbits)
        world.step()  # È notte.
        self.assertTrue(world.finished)
        self.assertEqual(world.deaths[DeathCause.HUNGER], 1)

    def test_meal_without_space_does_not_leave_a_pending_birth(self):
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 60
        for x, y in [(2, 3), (3, 2), (4, 3), (3, 4)]:
            world.set_water(x, y)
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals), (0, 85, 1))
        world.tiles[3][4] = Terrain.SHORT_GRASS
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals), (0, 80, 1))
        self.assertEqual(parent.position, (4, 3))

    def test_dawn_regrowth_and_drowning(self):
        world = World()
        world.tick = 7
        rabbit = world.new_rabbit(20, 20)
        rabbit.last_meal = 7
        world.rabbits = [rabbit]
        for x in range(20):
            world.tiles[0][x] = Terrain.SHORT_GRASS
        world.set_water(40, 0)   # lontana dall'erba bassa: la riva non c'entra
        world.step()
        self.assertEqual(world.tiles[0].count(Terrain.SHORT_GRASS), 15)
        self.assertIs(world.tiles[0][40], Terrain.WATER)
        world.set_water(*rabbit.position)
        self.assertTrue(world.finished)
        self.assertEqual(world.deaths[DeathCause.DROWNING], 1)

    def test_hibernation_lowers_hunger_and_expires(self):
        from azioni import consumo_fame, esegui, in_letargo
        from strumenti import STRUMENTI_AIUTANTE
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 95
        esito = esegui(world, {"tool": "letargo", "args": {"regione": "nord"}}, STRUMENTI_AIUTANTE)
        self.assertTrue(esito["eseguita"])
        self.assertTrue(in_letargo(world, parent))
        self.assertEqual(consumo_fame(world, parent), 2)
        world.tick = world.letargo_fine["nord"] + 1
        self.assertFalse(in_letargo(world, parent))
        self.assertEqual(consumo_fame(world, parent), 5)

    def test_fertilizer_regrows_grass_only_in_its_region_while_active(self):
        from azioni import celle_di, esegui, ricrescita_concime
        from strumenti import STRUMENTI_AIUTANTE
        world = World()
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        esegui(world, {"tool": "concime", "args": {"regione": "sud"}}, STRUMENTI_AIUTANTE)
        self.assertGreater(ricrescita_concime(world), 0)
        sud = set(celle_di("sud", world.width))
        alte = {(x, y) for y in range(world.height) for x in range(world.width)
                if world.tiles[y][x] is Terrain.TALL_GRASS}
        self.assertTrue(alte <= sud)
        world.tick = world.concime_fine["sud"] + 1
        self.assertEqual(ricrescita_concime(world), 0)

    def test_river_has_fords_without_water(self):
        from azioni import GUADO_OGNI, esegui
        world = World()
        esegui(world, {"tool": "crea_acqua", "args": {"forma": "fiume", "regione": "nord"}})
        colonne_asciutte = [x for x in range(world.width)
                            if all(world.tiles[y][x] is not Terrain.WATER for y in range(world.height))]
        self.assertGreaterEqual(len(colonne_asciutte), world.width // GUADO_OGNI)

    def test_young_rabbits_disperse_only_in_the_challenge(self):
        from world import DIRECTIONS, DISPERSAL_MIN_FOOD
        for survival in (False, True):
            world = World(survival=survival)
            world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
            world.tiles[64][70] = Terrain.TALL_GRASS        # erba a est
            rabbit = world.new_rabbit(64, 64)
            world.rabbits = [rabbit]
            world.tick = 17 * 8                              # primavera, di giorno
            rabbit.born_at = world.tick - MATURE_AGE         # giovane appena adulto
            rabbit.dispersal = 2 if survival else None       # nella sfida: verso sud
            world.daytime_actions([rabbit], {rabbit.position})
            if survival:
                self.assertEqual(rabbit.position, (64, 66))  # 2 celle a sud, non verso l'erba
            else:
                self.assertEqual(rabbit.position[1], 64)     # fuori dalla sfida va verso l'erba
            self.assertEqual(DIRECTIONS[2], (0, 1))
        rabbit.food = DISPERSAL_MIN_FOOD - 1                 # con fame torna a cercare erba
        self.assertIsNone(world.dispersal_direction(rabbit, rabbit.age(world.tick)))
        rabbit.food = 100
        rabbit.x, rabbit.y = 10, 64                          # a ovest, che all'inizio è in inverno
        world.tick = 3 * 8                                   # d'inverno resta nella tana
        rabbit.born_at = world.tick - MATURE_AGE
        self.assertEqual(world.season_of("ovest"), "Inverno")
        self.assertIsNone(world.dispersal_direction(rabbit, rabbit.age(world.tick)))

    def test_burrows_stop_hunger_and_draw_rabbits_in_winter(self):
        from azioni import consumo_fame, esegui
        from strumenti import STRUMENTI_AIUTANTE
        world = World(survival=True)
        world.tick = 15 * 8                                  # inverno al nord, di giorno
        self.assertEqual(world.season_of("nord"), "Inverno")
        rabbit = world.new_rabbit(60, 30)
        world.rabbits = [rabbit]
        esito = esegui(world, {"tool": "scava_tane", "args": {"regione": "nord"}}, STRUMENTI_AIUTANTE)
        self.assertTrue(esito["eseguita"])
        self.assertEqual(len(world.tane), 49)
        lontano = min(abs(x - 60) + abs(y - 30) for x, y in world.tane)
        for _ in range(lontano):
            world.daytime_actions([rabbit], {rabbit.position})
            if rabbit.position in world.tane:
                break
        self.assertIn(rabbit.position, world.tane)           # d'inverno va nella tana
        self.assertEqual(consumo_fame(world, rabbit), 0)     # e lì non consuma cibo
        posizione = rabbit.position
        world.tiles[posizione[1]][posizione[0]] = Terrain.TALL_GRASS
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.position, posizione)         # ci resta, senza mangiare
        self.assertEqual(rabbit.meals, 0)
        world.tick = 30 * 8                                  # in primavera esce
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.meals, 1)

    def test_grass_circles_appear_in_the_challenge_only(self):
        from azioni import ricrescita_sparsa
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.tick = 30 * 8                                  # primavera al nord
        with patch("azioni.CERCHI_ERBA", 20):
            nate = ricrescita_sparsa(world)
        self.assertGreater(nate, 0)
        alte = {(x, y) for y in range(world.height) for x in range(world.width)
                if world.tiles[y][x] is Terrain.TALL_GRASS}
        self.assertEqual(len(alte), nate)
        x, y = next(iter(alte))   # ogni cella alta ha intorno altre celle alte del suo cerchio
        vicine = sum((x + dx, y + dy) in alte for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        self.assertGreater(vicine, 1)

    def test_three_urges_escape_winter_eat_and_wander(self):
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        # all'inizio l'ovest è in inverno: chi è lì scappa verso una regione migliore
        rabbit = world.new_rabbit(10, 64)
        world.rabbits = [rabbit]
        self.assertTrue(world.winter_coming(10, 64))
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.position, (12, 64))          # 2 celle verso est: va al sud, in primavera
        # al nord (autunno) un coniglio sazio gira, uno affamato va verso l'erba
        sazio = world.new_rabbit(64, 20)
        world.tiles[20][70] = Terrain.TALL_GRASS
        world.rabbits = [sazio]
        with patch.object(world.rng, "randrange", return_value=3):   # gira verso ovest
            world.daytime_actions([sazio], {sazio.position})
        self.assertEqual(sazio.position, (63, 20))
        sazio.food = HUNGRY_FOOD - 1
        world.daytime_actions([sazio], {sazio.position})
        self.assertEqual(sazio.position, (64, 20))           # con fame torna verso l'erba a est

    def test_carrots_are_rare_and_stop_hunger_for_five_ticks(self):
        from azioni import CAROTE_AL_GIORNO, PASSI_CAROTA, consumo_fame, nascono_carote
        world = World(survival=True)
        nascono_carote(world)
        self.assertEqual(len(world.carote), CAROTE_AL_GIORNO)
        carota = next(iter(world.carote))
        rabbit = world.new_rabbit(*carota)
        world.rabbits = [rabbit]
        world.tick = 8                                       # di giorno
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertNotIn(carota, world.carote)               # mangiata
        self.assertEqual(rabbit.position, carota)            # mangiare occupa il passo
        for passo in range(PASSI_CAROTA):
            world.tick = 8 + passo
            self.assertEqual(consumo_fame(world, rabbit), 0)
        world.tick = 8 + PASSI_CAROTA                        # il sesto passo si torna a consumare
        self.assertGreater(consumo_fame(world, rabbit), 0)

    def test_grass_regrows_fast_only_near_water(self):
        from azioni import RAGGIO_RIVA, celle_di_riva, ricrescita_riva
        world = World()
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.set_water(64, 64)
        riva = celle_di_riva(world)
        self.assertEqual(len(riva), (2 * RAGGIO_RIVA + 1) ** 2 - 1)
        self.assertTrue(all(max(abs(x - 64), abs(y - 64)) <= RAGGIO_RIVA for x, y in riva))
        for _ in range(30):
            ricrescita_riva(world)
        lontane = [(x, y) for y in range(world.height) for x in range(world.width)
                   if max(abs(x - 64), abs(y - 64)) > RAGGIO_RIVA]
        self.assertTrue(all(world.tiles[y][x] is Terrain.SHORT_GRASS for x, y in lontane))
        self.assertTrue(all(world.tiles[y][x] is Terrain.TALL_GRASS for x, y in riva))
        world.meteo = dict.fromkeys(world.meteo, "inverno")
        for x, y in riva:
            world.tiles[y][x] = Terrain.SHORT_GRASS
        self.assertEqual(ricrescita_riva(world), 0)

    def test_baseline_burns_and_restores_grass_in_the_requested_region(self):
        world = World()
        world.set_water(63, 0)
        version = world.terrain_version

        incendio, = interpreta("Brucia l'erba a nord")
        self.assertTrue(esegui(world, incendio)["eseguita"])
        self.assertIs(world.tiles[0][64], Terrain.SHORT_GRASS)
        self.assertIs(world.tiles[-1][64], Terrain.TALL_GRASS)
        self.assertEqual(world.terrain_version, version + 1)

        ripristino, = interpreta("Ripristina l'erba a nord")
        self.assertTrue(esegui(world, ripristino)["eseguita"])
        self.assertIs(world.tiles[0][64], Terrain.TALL_GRASS)
        self.assertIs(world.tiles[0][63], Terrain.WATER)
        self.assertEqual(world.terrain_version, version + 2)

    def test_baseline_weather_changes_regrowth_and_winter_hunger(self):
        world = World()
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        pioggia, = interpreta("Fai piovere ovunque")
        self.assertTrue(esegui(world, pioggia)["eseguita"])
        world.regrow_grass()
        self.assertEqual(sum(row.count(Terrain.TALL_GRASS) for row in world.tiles), 10)

        inverno, = interpreta("Porta l'inverno a nord")
        self.assertTrue(esegui(world, inverno)["eseguita"])
        self.assertEqual((world.meteo["nord"], world.meteo["sud"]), ("inverno", "pioggia"))
        north = world.new_rabbit(64, 0)
        south = world.new_rabbit(64, world.height - 1)
        world.rabbits = [north, south]
        world.tick = 4
        world.step()
        self.assertEqual((north.hunger, south.hunger), (15, 5))

    def test_baseline_epidemic_removes_and_counts_only_rabbits_in_region(self):
        world = World()
        north = world.new_rabbit(64, 0)
        south = world.new_rabbit(64, world.height - 1)
        world.rabbits = [north, south]
        epidemia, = interpreta("Scatena un'epidemia a nord")
        with patch.object(world.rng, "random", return_value=0.0):
            result = esegui(world, epidemia)
        self.assertTrue(result["eseguita"])
        self.assertEqual(result["morti"], [north])
        self.assertEqual(world.rabbits, [south])
        self.assertEqual(world.deaths[DeathCause.EPIDEMIC], 1)

    def test_invalid_tool_arguments_leave_world_unchanged(self):
        world = World()
        weather_before = world.meteo.copy()
        result = esegui(world, {"tool": "cambia_meteo",
                                "args": {"evento": "pioggia", "regione": "luna"}})
        self.assertFalse(result["eseguita"])
        self.assertEqual(world.meteo, weather_before)

    def test_survival_restore_is_regional_and_renews_at_dawn(self):
        world = World(123, survival=True)
        restore, = interpreta("Ripristina l'erba a nord")
        global_restore, = interpreta("Ripristina tutta l'erba")
        self.assertFalse(esegui(world, global_restore)["eseguita"])
        for command in ("Scatena un'epidemia a nord", "Brucia l'erba a nord",
                        "Porta la siccità a nord", "Porta l'inverno a nord"):
            with self.subTest(command=command):
                call, = interpreta(command)
                self.assertFalse(esegui(world, call)["eseguita"])

        self.assertGreater(esegui(world, restore)["celle"], 0)
        self.assertIs(world.tiles[41][64], Terrain.BARREN)
        self.assertTrue(world.is_free(64, 41, set()))
        self.assertFalse(esegui(world, restore)["eseguita"])
        for _ in range(8):
            world.step()
        self.assertGreater(esegui(world, restore)["celle"], 0)
        self.assertIs(world.tiles[41][64], Terrain.BARREN)

    def test_seasons_and_wet_meadow_affect_dawn_regrowth(self):
        world = World(survival=True)
        self.assertEqual([world.season_of(r) for r in ("nord", "est", "sud", "ovest", "centro")],
                         ["Autunno", "Estate", "Primavera", "Inverno", None])
        self.assertEqual(world.days_until_season, 15)
        world.tick = 15 * 8                                  # prima rotazione, in senso orario
        self.assertEqual([world.season_of(r) for r in ("nord", "est", "sud", "ovest")],
                         ["Inverno", "Autunno", "Estate", "Primavera"])
        self.assertEqual((world.season_factor("nord"), world.season_factor("centro")), (0.2, 1.0))

        world.tiles = [[Terrain.BARREN] * world.width for _ in range(world.height)]
        wet_x, wet_y = next(iter(world.wet_tiles))
        world.tiles[wet_y][wet_x] = Terrain.SHORT_GRASS
        world.tiles[9][9] = Terrain.SHORT_GRASS
        # qui si prova l'estrazione pesata: i cerchi d'erba (azioni.ricrescita_sparsa) sono spenti
        # e ricresce una cella sola; (9, 9) è al nord, in inverno, la riva umida al centro
        with patch.object(world.rng, "random", return_value=0.5), patch("azioni.CERCHI_ERBA", 0), \
                patch("azioni.GRASS_REGROWTH", 1):
            world.regrow_grass()
        self.assertIs(world.tiles[wet_y][wet_x], Terrain.TALL_GRASS)
        self.assertIs(world.tiles[9][9], Terrain.SHORT_GRASS)
        self.assertIs(world.tiles[41][64], Terrain.BARREN)

        world.tick = 30 * 8
        self.assertEqual((world.season_of("nord"), world.days_until_season), ("Primavera", 15))
        self.assertGreater(world.season_factor("nord"), 1)

    def test_survival_epidemic_warns_one_day_before_affecting_only_the_target_region(self):
        world = World(survival=True)
        for day in (6, 26):
            with self.subTest(day=day):
                world.tick = day * 8 - 1
                north = world.new_rabbit(60, 10)
                north_neighbor = world.new_rabbit(66, 10)
                center = world.new_rabbit(60, 55)
                world.rabbits = [north, north_neighbor, center]
                with (patch.object(world.rng, "random", return_value=0.2),
                      patch.object(world, "daytime_actions")):
                    world.step()
                    self.assertEqual(world.epidemic_region, "nord")
                    self.assertEqual(world.rabbits, [north, north_neighbor, center])
                    for _ in range(8):
                        world.step()
                    self.assertIsNone(world.epidemic_region)
                    self.assertEqual(world.last_epidemic, (day + 1, "nord", 2))
                    self.assertEqual(world.rabbits, [center])
        self.assertEqual(world.deaths[DeathCause.EPIDEMIC], 4)

    def test_reproducible_runs_and_unique_occupation(self):
        for seed in (1, 42, 123):
            first, second = World(seed), World(seed)
            for _ in range(120):
                first.step()
                second.step()
                self.assertEqual(first.rabbits, second.rabbits)
                self.assertEqual(first.deaths, second.deaths)
                occupied = {rabbit.position for rabbit in first.rabbits}
                self.assertEqual(len(occupied), len(first.rabbits))
                self.assertTrue(all(first.tiles[y][x] is not Terrain.WATER for x, y in occupied))
            self.assertEqual(first.tiles, second.tiles)

    @staticmethod
    def corridor(population):
        world = World()
        world.tiles = [[Terrain.WATER] * world.width for _ in range(world.height)]
        for x in range(1, population + 2):
            world.tiles[1][x] = Terrain.SHORT_GRASS
        rabbits = [world.new_rabbit(x, 1) for x in range(1, population + 1)]
        world.rabbits = rabbits.copy()
        return world, rabbits

    @staticmethod
    def rabbit_at_next_age(age, tick=17):
        world = World()
        world.tick = tick + 1 - age
        parent = world.new_rabbit(3, 3)
        world.rabbits = [parent]
        world.tick = tick
        return world, parent


if __name__ == "__main__":
    unittest.main()
