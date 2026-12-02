import json
import os
import subprocess
import sys
import unittest

# I test del motore usano coordinate scritte per la mappa da 128: le regole sono le stesse
# a ogni lato. La mappa del gioco (64) ha i suoi test in MappaPiccolaTests, in un processo a parte.
os.environ["GODMODE_MAPPA"] = "128"
from io import BytesIO
from itertools import combinations
from unittest.mock import patch

from azioni import (aggiorna_eventi, aggiorna_meteore, celle_di_riva, esegui, esegui_comando_divino,
                    prato_umido_attivo, regione_di)
from baseline import interpreta
from world import (HUNGRY_FOOD, MATURE_AGE, METEORA_VOLO_MS, SEASON_DAYS, TICKS_PER_DAY,
                   DeathCause, Terrain, World, calendar_time)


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
        self.assertEqual([rabbit.food for rabbit in rabbits], [100, 100])

    def test_no_third_scan_when_space_opens_in_second(self):
        world, rabbits = self.corridor(3)
        with patch.object(world.rng, "shuffle"), patch.object(world.rng, "randrange", return_value=1):
            world.step()
        self.assertEqual([rabbit.position for rabbit in rabbits], [(1, 1), (3, 1), (4, 1)])
        self.assertEqual([rabbit.food for rabbit in rabbits], [100, 100, 100])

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
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (40, 1, 1))   # il cibo si consuma a fine giornata
        self.assertIs(world.tiles[1][1], Terrain.SHORT_GRASS)
        world.tiles[1][1] = Terrain.TALL_GRASS
        world.step()
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (40, 1, 1))
        world.tick = 4
        position = rabbit.position
        world.step()
        self.assertEqual((rabbit.position, rabbit.food, rabbit.last_meal), (position, 40, 1))
        self.assertIs(world.tiles[rabbit.y][rabbit.x], Terrain.TALL_GRASS)

    def test_full_food_decides_the_meal_by_chance(self):
        for roll, expected_meals in [(0.25, 1), (0.75, 0)]:
            world = World()
            rabbit = world.new_rabbit(2, 2)
            world.rabbits = [rabbit]
            with patch.object(world.rng, "random", return_value=roll):
                world.step()
            self.assertEqual((rabbit.food, rabbit.meals), (100, expected_meals))

    def test_birth_requires_fertile_age_and_at_least_ninety_food_after_meal(self):
        for age, food, births, remaining_food in (
            (15, 60, 0, 90),
            (16, 59, 0, 89),
            (16, 60, 1, 50),
            (40, 65, 1, 55),
            (55, 95, 1, 60),
            (56, 60, 0, 90),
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
        self.assertEqual((world.births, parent.food, parent.meals), (0, 95, 0))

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

    def test_zero_food_leaves_one_day_to_eat(self):
        world, rabbit = self.rabbit_at_next_age(age=16, tick=15)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]   # niente da mangiare
        rabbit.food = 5
        world.step()                                   # fine del giorno: 5 - 10, resta a 0
        self.assertEqual((world.tick, rabbit.hunger), (16, 100))
        for _ in range(7):
            world.step()
        self.assertIn(rabbit, world.rabbits)           # un giorno intero per mangiare
        world.step()                                   # fine del giorno dopo, ancora a 0
        self.assertTrue(world.finished)
        self.assertEqual(world.deaths[DeathCause.HUNGER], 1)

    def test_meal_without_space_does_not_leave_a_pending_birth(self):
        world, parent = self.rabbit_at_next_age(age=16)
        parent.food = 60
        for x, y in [(2, 3), (3, 2), (4, 3), (3, 4)]:
            world.set_water(x, y)
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals), (0, 90, 1))
        world.tiles[3][4] = Terrain.SHORT_GRASS
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals), (0, 90, 1))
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
        self.assertEqual(consumo_fame(world, parent), 4)
        world.tick = world.letargo_fine["nord"] + 1
        self.assertFalse(in_letargo(world, parent))
        self.assertEqual(consumo_fame(world, parent), 10)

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

    def test_mountains_are_large_fixed_and_outside_the_starting_pasture(self):
        first, second = World(42, survival=True), World(123, survival=True)

        def mountain_tiles(world):
            return {(x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row)
                    if tile is Terrain.MOUNTAIN}

        self.assertEqual(len(first.mountains), 3)
        self.assertEqual(first.mountains, second.mountains)
        rocks = mountain_tiles(first)
        self.assertEqual(rocks, mountain_tiles(second))
        for left, top in first.mountains:
            footprint = {(x, y) for x, y in rocks if left <= x < left + 30 and top <= y < top + 24}
            self.assertGreater(len(footprint), 400)
        self.assertTrue(rocks.isdisjoint(first.acqua_iniziale))
        self.assertTrue(rocks.isdisjoint(first.wet_tiles))
        self.assertTrue(all(rabbit.position not in rocks for rabbit in first.rabbits))

    def test_rabbits_find_a_route_around_a_mountain_and_cannot_jump_it(self):
        world = World()
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        rocks = {(3, 1), (3, 2), (3, 3)}
        for x, y in rocks:
            world.tiles[y][x] = Terrain.MOUNTAIN
        world.tiles[2][4] = Terrain.TALL_GRASS
        rabbit = world.new_rabbit(1, 2)
        occupied = {rabbit.position}
        self.assertTrue(world.try_move(rabbit, occupied, direction=1, distance=2))
        self.assertEqual(rabbit.position, (2, 2))
        self.assertEqual(world.direction_toward_grass(rabbit, occupied), (0, 6))
        for _ in range(6):
            direction, _ = world.direction_toward_grass(rabbit, occupied)
            self.assertTrue(world.try_move(rabbit, occupied, direction, distance=1))
            self.assertNotIn(rabbit.position, rocks)
        self.assertEqual(rabbit.position, (4, 2))

    def test_water_tools_skip_mountains_and_count_only_new_water(self):
        for shape, choice in (("fiume", 0), ("lago", (23, 54))):
            with self.subTest(shape=shape):
                world = World(42, survival=True)
                rocks = {(x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row)
                         if tile is Terrain.MOUNTAIN}
                before = sum(row.count(Terrain.WATER) for row in world.tiles)
                rock = next(iter(rocks))
                self.assertFalse(world.set_water(*rock))
                with patch.object(world.rng, "choice", return_value=choice):
                    result = esegui(world, {"tool": "crea_acqua",
                                           "args": {"forma": shape, "regione": "ovest"}})
                after = sum(row.count(Terrain.WATER) for row in world.tiles)
                self.assertTrue(result["eseguita"])
                self.assertGreater(after, before)
                self.assertIn(f": {after - before} celle d'acqua", result["messaggio"])
                self.assertTrue(all(world.tiles[y][x] is Terrain.MOUNTAIN for x, y in rocks))
                # In entrambi i casi, una cella rocciosa cade nella sagoma della nuova acqua.
                self.assertIs(world.tiles[54][21], Terrain.MOUNTAIN)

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
            world.tick = 2 * SEASON_DAYS * TICKS_PER_DAY      # primavera, di giorno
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
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        rabbit.born_at = world.tick - MATURE_AGE
        self.assertEqual(world.season, "Inverno")
        self.assertIsNone(world.dispersal_direction(rabbit, rabbit.age(world.tick)))

    def test_burrows_stop_hunger_and_draw_rabbits_in_winter(self):
        from azioni import consumo_fame, esegui
        from strumenti import STRUMENTI_AIUTANTE
        world = World(survival=True)
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        self.assertEqual(world.season, "Inverno")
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
        rabbit.food = 60                                     # con fame mangia (sazio girerebbe)
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.meals, 1)

    def test_grass_circles_appear_in_the_challenge_only(self):
        from azioni import ricrescita_sparsa
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.tick = 2 * SEASON_DAYS * TICKS_PER_DAY
        with patch("azioni.CERCHI_ERBA", 20):
            nate = ricrescita_sparsa(world)
        self.assertGreater(nate, 0)
        alte = {(x, y) for y in range(world.height) for x in range(world.width)
                if world.tiles[y][x] is Terrain.TALL_GRASS}
        self.assertEqual(len(alte), nate)
        x, y = next(iter(alte))   # ogni cella alta ha intorno altre celle alte del suo cerchio
        vicine = sum((x + dx, y + dy) in alte for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        self.assertGreater(vicine, 1)

    def test_rabbits_wander_when_full_and_seek_grass_when_hungry(self):
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        sazio = world.new_rabbit(64, 20)
        world.tiles[20][70] = Terrain.TALL_GRASS
        world.rabbits = [sazio]
        with patch.object(world.rng, "random", return_value=0.9), \
                patch.object(world.rng, "randrange", return_value=3), \
                patch.object(world.rng, "randint", return_value=3):   # gira verso ovest, salto di 3
            world.daytime_actions([sazio], {sazio.position})
        self.assertEqual(sazio.position, (61, 20))
        sazio.food = HUNGRY_FOOD - 1
        world.daytime_actions([sazio], {sazio.position})
        self.assertEqual(sazio.position, (62, 20))           # con fame torna verso l'erba a est
        sazio.born_at -= MATURE_AGE                          # da adulto corre: salto di 3
        with patch.object(world.rng, "randint", return_value=3):
            world.daytime_actions([sazio], {sazio.position})
        self.assertEqual(sazio.position, (65, 20))

    def test_wandering_rabbits_eat_only_below_threshold(self):
        from world import WANDER_EAT_BELOW
        world = World(survival=True)
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        world.tiles = [[Terrain.TALL_GRASS] * world.width for _ in range(world.height)]
        rabbit = world.new_rabbit(64, 20)
        world.rabbits = [rabbit]
        rabbit.food = WANDER_EAT_BELOW
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.meals, 0)                    # gira senza fermarsi
        self.assertNotEqual(rabbit.position, (64, 20))
        rabbit.food = WANDER_EAT_BELOW - 1
        world.tick += 1
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.meals, 1)                    # sotto la soglia mangia

    def test_crowded_rabbits_move_away_from_the_group(self):
        from world import CROWD_LIMIT
        world = World(survival=True)
        world.tiles = [[Terrain.TALL_GRASS] * world.width for _ in range(world.height)]
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        rabbit = world.new_rabbit(60, 60)
        group = [world.new_rabbit(62, 57 + i) for i in range(CROWD_LIMIT)]   # il gruppo è a est
        world.rabbits = [rabbit, *group]
        count, away = world.neighbours(world.rabbits)[rabbit.id]
        self.assertEqual((count, away), (CROWD_LIMIT, 3))    # 8 vicini, si scappa a ovest
        rabbit.food = 60                                     # avrebbe mangiato l'erba alta
        for other in group:
            other.movement_blocked_until = world.tick + 10   # il gruppo resta dov'è
        world.daytime_actions(list(world.rabbits), {r.position for r in world.rabbits})
        self.assertEqual(rabbit.meals, 0)
        self.assertLess(rabbit.x, 60)
        rabbit.x, rabbit.y = 60, 60
        rabbit.food = 40                                     # con troppa fame mangia lo stesso
        world.tick += 1
        world.daytime_actions(list(world.rabbits), {r.position for r in world.rabbits})
        self.assertEqual(rabbit.meals, 1)

    def test_isolated_fertile_rabbit_eats_to_give_birth(self):
        world = World(survival=True)
        world.tiles = [[Terrain.TALL_GRASS] * world.width for _ in range(world.height)]
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        rabbit = world.new_rabbit(60, 60)
        rabbit.born_at = world.tick - MATURE_AGE             # adulto e fertile
        rabbit.food = 95                                     # sazio: di solito girerebbe
        world.rabbits = [rabbit]
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(rabbit.meals, 1)                    # da solo mangia per partorire
        self.assertEqual(rabbit.position, (60, 60))

    def test_litters_in_the_challenge_cost_more_food(self):
        from world import BIRTH_FOOD_COST, LITTER_EXTRA_COST
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        parent = world.new_rabbit(64, 64)
        parent.food = 100
        with patch.object(world.rng, "randint", return_value=2):
            newborns = world.reproduce([parent], {parent.position})
        self.assertEqual(len(newborns), 2)                   # cucciolata da 2
        self.assertEqual(parent.food, 100 - BIRTH_FOOD_COST - LITTER_EXTRA_COST)
        self.assertEqual(len({child.position for child in newborns}), 2)
        classic = World()                                     # fuori dalla sfida, un cucciolo
        genitore = classic.new_rabbit(64, 64)
        genitore.food = 100
        self.assertEqual(len(classic.reproduce([genitore], {genitore.position})), 1)

    def test_rabbits_run_to_a_nearby_carrot(self):
        from world import CARROT_SEARCH
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        rabbit = world.new_rabbit(64, 64)
        world.rabbits = [rabbit]
        world.carote = {(64 + CARROT_SEARCH + 1, 64)}       # troppo lontana: non la vede
        self.assertIsNone(world.direction_toward_carrot(rabbit, {rabbit.position}))
        world.carote = {(70, 64)}
        for _ in range(6):
            world.daytime_actions([rabbit], {rabbit.position})
            if rabbit.position == (70, 64):
                break
        self.assertEqual(rabbit.position, (70, 64))         # ci è corso dritto
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertEqual(world.carote, set())                # e l'ha mangiata
        rabbit.inappetente_fino = world.tick + 10            # chi non può mangiare non la cerca
        world.carote = {(75, 64)}
        with patch.object(world, "direction_toward_carrot") as cerca:
            world.daytime_actions([rabbit], {rabbit.position})
        cerca.assert_not_called()

    def test_local_helper_reads_ollama_tool_calls(self):
        import aiutante
        risposta = {"message": {"content": "", "tool_calls": [
            {"function": {"name": "concime", "arguments": {"regione": "sud", "racconto": "Ciao."}}}]}}
        with patch("urllib.request.urlopen", return_value=BytesIO(json.dumps(risposta).encode())) as apri, \
                patch.object(aiutante, "LOG", aiutante.LOG.parent / "log_test_locale.jsonl"):
            chiamate = aiutante.llm_da_testo("stato", con_racconto=True, locale="")
        self.addCleanup(lambda: (aiutante.LOG.parent / "log_test_locale.jsonl").unlink(missing_ok=True))
        self.assertEqual(chiamate, [{"tool": "concime", "args": {"regione": "sud"}}])
        self.assertEqual(aiutante.llm_da_testo.ultima["racconto"], "Ciao.")
        corpo = json.loads(apri.call_args.args[0].data)
        self.assertEqual(corpo["model"], aiutante.MODELLO_LOCALE)
        self.assertTrue(corpo["tools"])

    def test_wandering_rabbits_head_for_the_emptiest_region(self):
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        sazio = world.new_rabbit(64, 20)
        folla = [world.new_rabbit(x, 5) for x in range(40, 90, 5)]   # il nord è affollato
        world.rabbits = [sazio, *folla]
        with patch.object(world.rng, "random", return_value=0.1):   # sceglie la zona vuota
            self.assertNotEqual(world.wander_direction(sazio), 0)  # non va a nord

    def test_long_jump_stops_before_obstacles(self):
        world = World(survival=True)
        world.tiles = [[Terrain.SHORT_GRASS] * world.width for _ in range(world.height)]
        rabbit = world.new_rabbit(10, 10)
        world.tiles[10][13] = Terrain.WATER
        self.assertTrue(world.try_move(rabbit, {rabbit.position}, direction=1, distance=3))
        self.assertEqual(rabbit.position, (12, 10))          # si ferma prima dell'acqua

    def test_carrots_are_rare_and_skip_the_day_of_hunger(self):
        from azioni import PROBABILITA_CAROTA, consumo_fame, nascono_carote
        world = World(survival=True)
        with patch.object(world.rng, "random", return_value=PROBABILITA_CAROTA):
            nascono_carote(world)                            # oltre la probabilità: niente
        self.assertEqual(world.carote, set())
        nascono_carote_ok = PROBABILITA_CAROTA - 0.01
        with patch.object(world.rng, "random", return_value=nascono_carote_ok):
            nascono_carote(world)
        self.assertEqual(len(world.carote), 1)
        carota = next(iter(world.carote))
        rabbit = world.new_rabbit(*carota)
        world.rabbits = [rabbit]
        world.tick = 8                                       # di giorno
        world.daytime_actions([rabbit], {rabbit.position})
        self.assertNotIn(carota, world.carote)               # mangiata
        self.assertEqual(rabbit.position, carota)            # mangiare occupa il passo
        world.tick = 16                                      # fine di quel giorno: niente consumo
        self.assertEqual(consumo_fame(world, rabbit), 0)
        world.tick = 24                                      # il giorno dopo si torna a consumare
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
        world.tick = 7
        world.step()                                         # fine del giorno
        self.assertEqual((north.hunger, south.hunger), (30, 10))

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
        world.tiles[30][64] = Terrain.SHORT_GRASS            # erba mangiata a nord
        self.assertGreater(esegui(world, restore)["celle"], 0)
        self.assertIs(world.tiles[41][64], Terrain.BARREN)

    def test_global_season_changes_every_fifteen_days(self):
        from azioni import totale_di_ricrescita
        world = World(survival=True)
        for index, (season, following, factor, growth) in enumerate((
            ("Autunno", "Inverno", 1.0, 5),
            ("Inverno", "Primavera", 0.2, 1),
            ("Primavera", "Estate", 2.0, 10),
            ("Estate", "Autunno", 1.75, 9),
        )):
            with self.subTest(season=season):
                world.tick = index * SEASON_DAYS * TICKS_PER_DAY
                self.assertEqual((world.season, world.next_season, world.season_factor), (season, following, factor))
                self.assertEqual(world.days_until_season, SEASON_DAYS)
                self.assertEqual(totale_di_ricrescita(world), growth)
                world.tick += SEASON_DAYS * TICKS_PER_DAY - 1
                self.assertEqual((world.season, world.days_until_season), (season, 1))
                world.tick += 1
                self.assertEqual(world.season, following)

    def test_wet_meadow_retains_its_regrowth_bonus_in_winter(self):
        world = World(survival=True)
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        world.tiles = [[Terrain.BARREN] * world.width for _ in range(world.height)]
        wet_x, wet_y = next(iter(world.wet_tiles))
        world.tiles[wet_y][wet_x] = Terrain.SHORT_GRASS
        world.tiles[9][9] = Terrain.SHORT_GRASS
        # In inverno ricresce una cella sola e il prato umido pesa di più.
        with patch.object(world.rng, "random", return_value=0.5), patch("azioni.CERCHI_ERBA", 0):
            world.regrow_grass()
        self.assertIs(world.tiles[wet_y][wet_x], Terrain.TALL_GRASS)
        self.assertIs(world.tiles[9][9], Terrain.SHORT_GRASS)
        self.assertIs(world.tiles[41][64], Terrain.BARREN)

    def test_water_remains_liquid_when_winter_begins(self):
        world = World(survival=True)
        world.set_water(10, 64)
        world.set_water(64, 10)
        world.tick = SEASON_DAYS * TICKS_PER_DAY - 1
        with patch.object(world.rng, "random", return_value=0.5):
            world.step()

        self.assertEqual(world.season, "Inverno")
        self.assertIs(world.tiles[64][10], Terrain.WATER)
        self.assertIs(world.tiles[10][64], Terrain.WATER)
        self.assertIs(world.tiles[64][64], Terrain.WATER)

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


class EventiDiviniTests(unittest.TestCase):
    @staticmethod
    def evento(world, nome, regione="centro", **args):
        posizione = {"regione": regione} if regione is not None else {}
        return esegui_comando_divino(world, {"tool": nome, "args": {**posizione, **args}})

    def test_tornado_moves_kills_and_changes_each_terrain_on_its_path(self):
        world = World()
        world.tiles[64][65:67] = [Terrain.WATER, Terrain.SHORT_GRASS]
        world.rabbits = [world.new_rabbit(x, y) for x, y in ((66, 64), (69, 64), (90, 90))]
        self.assertTrue(self.evento(world, "tornado", direzione="est", larghezza=1, durata_tick=2)["eseguita"])
        self.assertEqual(world.tiles[64][64:67], [Terrain.SHORT_GRASS, Terrain.SHORT_GRASS, Terrain.BARREN])
        self.assertEqual(world.deaths[DeathCause.TORNADO], 1)
        world.step()
        self.assertEqual(world.deaths[DeathCause.TORNADO], 2)
        self.assertEqual(world.tornado_attivi, [])

    def test_tornado_can_stop_before_touching_water(self):
        world = World()
        world.tiles[64][65] = Terrain.WATER
        self.assertTrue(self.evento(world, "tornado", direzione="est", larghezza=1, ferma_al_lago=True)["eseguita"])
        self.assertEqual(world.tiles[64][64:67], [Terrain.SHORT_GRASS, Terrain.WATER, Terrain.TALL_GRASS])
        self.assertEqual(world.tornado_attivi, [])

    def test_fire_melts_ice_and_stays_lethal_until_expiration(self):
        world = World()
        world.tiles[64][65:68] = [Terrain.SHORT_GRASS, Terrain.ICE, Terrain.TALL_GRASS]
        world.ghiaccio_fine[66, 64] = 10
        world.rabbits = [world.new_rabbit(x, y) for x, y in ((65, 64), (90, 90), (100, 100))]
        self.assertTrue(self.evento(world, "fuoco", forma="striscia", direzione="est", durata_tick=2)["eseguita"])
        self.assertEqual(world.tiles[64][64:68], [Terrain.BARREN, Terrain.BARREN, Terrain.WATER, Terrain.TALL_GRASS])
        self.assertNotIn((66, 64), world.ghiaccio_fine)
        self.assertEqual(world.deaths[DeathCause.FIRE], 1)
        world.rabbits[0].x, world.rabbits[0].y = (64, 64)
        world.step()
        self.assertEqual(world.deaths[DeathCause.FIRE], 2)
        world.step()
        self.assertEqual(world.fuoco_fine, {})

    def test_meteor_turns_water_into_a_burning_crater(self):
        world = World()
        world.tiles[64][64] = Terrain.WATER
        world.rabbits = [world.new_rabbit(65, 64), world.new_rabbit(90, 90)]
        self.assertTrue(self.evento(world, "meteore", raggio=1, durata_tick=3)["eseguita"])
        self.assertIsNone(aggiorna_meteore(world, METEORA_VOLO_MS - 1))
        self.assertIs(world.tiles[64][64], Terrain.WATER)
        self.assertEqual(len(world.rabbits), 2)
        self.assertFalse(world.fuoco_fine)
        self.assertFalse(world.centri_meteore)
        self.assertEqual(aggiorna_meteore(world, 1), 1)
        self.assertEqual(len(world.impatti_meteore), 5)
        self.assertEqual(set(world.fuoco_fine), world.impatti_meteore)
        self.assertTrue(all(world.tiles[y][x] is Terrain.BARREN for x, y in world.impatti_meteore))
        self.assertEqual(world.deaths[DeathCause.METEOR], 1)
        self.assertEqual(world.deaths[DeathCause.FIRE], 0)

    def test_meteor_preserves_mountain_tiles_inside_the_impact(self):
        world = World()
        world.tiles[64][65] = Terrain.MOUNTAIN
        result = self.evento(world, "meteore", raggio=1, durata_tick=3)
        self.assertTrue(result["eseguita"])
        aggiorna_meteore(world, METEORA_VOLO_MS)
        self.assertIs(world.tiles[64][65], Terrain.MOUNTAIN)
        self.assertNotIn((65, 64), world.impatti_meteore)
        self.assertNotIn((65, 64), world.fuoco_fine)
        self.assertIs(world.tiles[64][64], Terrain.BARREN)

    def test_meteor_above_the_normal_diameter_uses_its_full_circular_footprint(self):
        world = World()
        self.assertTrue(self.evento(world, "meteore", bersaglio="bordo_nord", diametro=30)["eseguita"])
        world.step()
        self.assertFalse(world.meteore_in_volo)
        area = world.impatti_meteore
        left, right = min(x for x, _ in area), max(x for x, _ in area)
        top, bottom = min(y for _, y in area), max(y for _, y in area)
        self.assertEqual((right - left + 1, bottom - top + 1), (30, 30))
        self.assertTrue({(left, top), (left, bottom), (right, top), (right, bottom)}.isdisjoint(area))
        self.assertGreater(len({regione_di(x, y, world.width) for x, y in area}), 1)

    def test_game_uses_the_meteor_flight_timer_even_when_paused(self):
        from game import Game

        game = Game(seed=123, tick_ms=500)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        game.paused = True
        self.assertTrue(self.evento(game.world, "meteore", diametro=15)["eseguita"])
        game.update(METEORA_VOLO_MS - 1)
        self.assertEqual(game.world.tick, 0)
        self.assertFalse(game.world.impatti_meteore)
        game.update(1)
        self.assertEqual(game.world.tick, 0)
        self.assertTrue(game.world.impatti_meteore)
        self.assertIn("Impatto meteore", game.avviso[1])
        self.assertIsNone(game.banner_aperto)

    def test_epidemic_waves_respect_region_and_hibernation(self):
        world = World()
        nord = world.new_rabbit(64, 0)
        sud = world.new_rabbit(64, 127)
        world.rabbits = [nord, sud]
        world.letargo_fine = {"nord": 0}
        with patch.object(world.rng, "random", return_value=0.0):
            self.assertTrue(self.evento(world, "epidemia", "nord", ondate=2, risparmia_letargo=True)["eseguita"])
            self.assertEqual(world.rabbits, [nord, sud])
            world.tick = TICKS_PER_DAY
            aggiorna_eventi(world)
        self.assertEqual(world.rabbits, [sud])
        self.assertEqual(world.deaths[DeathCause.EPIDEMIC], 1)

    def test_freeze_suspends_both_shore_bonuses_until_thaw(self):
        world = World(survival=True)
        for x, y in world.wet_tiles:
            world.tiles[y][x] = Terrain.SHORT_GRASS
        self.assertTrue(self.evento(world, "ghiaccio", porzione="nord", durata_giorni=2)["eseguita"])
        self.assertIs(world.tiles[59][64], Terrain.ICE)
        self.assertIs(world.tiles[69][64], Terrain.WATER)
        self.assertTrue(celle_di_riva(world))
        world.tick += TICKS_PER_DAY
        self.assertTrue(self.evento(world, "ghiaccio", durata_giorni=1)["eseguita"])
        self.assertFalse(celle_di_riva(world))
        self.assertFalse(prato_umido_attivo(world))
        world.tick += TICKS_PER_DAY
        aggiorna_eventi(world)
        self.assertTrue(celle_di_riva(world))
        self.assertEqual(prato_umido_attivo(world), world.wet_tiles)

    def test_timed_ice_can_melt_in_winter(self):
        world = World(survival=True)
        world.tick = SEASON_DAYS * TICKS_PER_DAY
        world.set_water(10, 64)
        self.assertTrue(self.evento(world, "ghiaccio", "ovest", x=10, y=64, durata_giorni=1)["eseguita"])
        self.assertIs(world.tiles[64][10], Terrain.ICE)
        world.tick += TICKS_PER_DAY
        aggiorna_eventi(world)
        self.assertIs(world.tiles[64][10], Terrain.WATER)
        self.assertNotIn((10, 64), world.ghiaccio_fine)

    def test_meteor_keeps_exact_center_and_rejects_an_impact_beyond_the_map(self):
        world = World()
        fuori = self.evento(world, "meteore", None, x=127, y=75, diametro=15)
        self.assertFalse(fuori["eseguita"])
        self.assertIn("supera il bordo", fuori["messaggio"])
        self.assertIn("1 tile", fuori["messaggio"])
        quasi = self.evento(world, "meteore", None, x=115, y=75, diametro=26)
        self.assertFalse(quasi["eseguita"])
        self.assertIn("25 tile", quasi["messaggio"])
        self.assertFalse(world.meteore_in_volo)
        self.assertFalse(world.cooldown_eventi_fine)

        esito = self.evento(world, "meteore", None, x=115, y=75, diametro=25)
        self.assertTrue(esito["eseguita"])
        self.assertIn("(115, 75)", esito["messaggio"])
        meteora, = world.meteore_in_volo
        self.assertEqual(meteora.impatto.centro, (115.5, 75.5))
        aggiorna_meteore(world, METEORA_VOLO_MS)
        self.assertIs(world.tiles[75][115], Terrain.BARREN)
        self.assertEqual(max(x for x, y in world.impatti_meteore), 127)

    def test_meteor_size_limit_is_derived_from_the_map_before_allocating_its_footprint(self):
        world = World()
        with patch("azioni._offset_impatto_meteora") as offset:
            esito = self.evento(world, "meteore", diametro=150)
            self.assertFalse(esito["eseguita"])
            self.assertIn(f"massimo sulla mappa è {world.width} tile", esito["messaggio"])
            offset.assert_not_called()
        self.assertFalse(world.meteore_in_volo)
        self.assertFalse(world.cooldown_eventi_fine)

        self.assertTrue(self.evento(world, "meteore", raggio=15)["eseguita"])
        self.assertEqual(world.meteore_in_volo[0].impatto.diametro, 31)

    def test_exact_coordinates_for_fire_tornado_ice_and_epidemic(self):
        world = World()
        self.assertTrue(self.evento(world, "fuoco", None, x=0, y=0, raggio=1)["eseguita"])
        self.assertIs(world.tiles[0][0], Terrain.BARREN)
        self.assertTrue(self.evento(world, "tornado", None, x=10, y=13, direzione="est",
                                    larghezza=1)["eseguita"])
        self.assertEqual(world.tratti_tornado[0].inizio, (10.5, 13.5))

        world.tiles[90][80:82] = [Terrain.WATER, Terrain.WATER]
        world.tiles[90][83] = Terrain.WATER
        self.assertFalse(self.evento(world, "ghiaccio", None, x=82, y=90)["eseguita"])
        self.assertTrue(self.evento(world, "ghiaccio", None, x=80, y=90)["eseguita"])
        self.assertEqual(world.tiles[90][80:84], [Terrain.ICE, Terrain.ICE, Terrain.TALL_GRASS, Terrain.WATER])

        nord = world.new_rabbit(100, 0)
        sud = world.new_rabbit(64, 127)
        world.rabbits = [nord, sud]
        with patch.object(world.rng, "random", return_value=0.0):
            self.assertTrue(self.evento(world, "epidemia", None, x=100, y=0)["eseguita"])
        self.assertEqual(world.rabbits, [sud])

    def test_cooldown_is_per_event_starts_on_acceptance_and_expires_after_one_day(self):
        world = World()
        self.assertTrue(self.evento(world, "meteore", None, x=115, y=75)["eseguita"])
        self.assertFalse(world.impatti_meteore)
        esito = self.evento(world, "meteore", "nord")
        self.assertFalse(esito["eseguita"])
        self.assertIn(f"Tick rimanenti: {TICKS_PER_DAY}", esito["messaggio"])
        self.assertEqual(len(world.meteore_in_volo), 1)
        self.assertTrue(self.evento(world, "fuoco", None, x=0, y=0, raggio=1)["eseguita"])
        world.tick = TICKS_PER_DAY - 1
        self.assertIn("Tick rimanenti: 1", self.evento(world, "meteore")["messaggio"])
        world.tick += 1
        self.assertTrue(self.evento(world, "meteore")["eseguita"])

    def test_missing_or_invalid_coordinates_do_not_consume_cooldown(self):
        world = World()
        for args in ({}, {"x": 115}, {"x": 128, "y": 75}, {"x": -1, "y": 75}, {"x": True, "y": 75}):
            with self.subTest(args=args):
                self.assertFalse(self.evento(world, "meteore", None, **args)["eseguita"])
        self.assertFalse(world.meteore_in_volo)
        self.assertFalse(world.cooldown_eventi_fine)

    def test_invalid_event_values_are_rejected_before_modifying_the_map(self):
        world = World()
        for nome, args in (("tornado", {"direzione": "est", "larghezza": 0}),
                           ("fuoco", {"durata_tick": -1}), ("meteore", {"numero": 0}),
                           ("meteore", {"diametro": 0}),
                           ("epidemia", {"ondate": False}), ("ghiaccio", {"massimo_celle": 0})):
            with self.subTest(nome=nome):
                self.assertFalse(self.evento(world, nome, **args)["eseguita"])
        self.assertEqual(world.terrain_version, 0)
        self.assertEqual(len(world.rabbits), 5)

    def test_local_chat_uses_ollama_schema_and_applies_the_interpreted_event(self):
        from game import Game, prepara_interprete

        chiamata = {"tool": "fuoco", "args": {"regione": "centro", "raggio": 2, "durata_tick": 6}}
        corpo = {"message": {"content": json.dumps({"azioni": [chiamata], "testo": ""})}}
        with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())) as apri:
            interprete, nome = prepara_interprete("ollama")
            game = Game(seed=123, interprete=interprete, nome_interprete=nome, eventi_divini=True)
            self.addCleanup(game.executor.shutdown)
            self.addCleanup(game.executor_aiutante.shutdown)
            game.comando = "Incendia il centro con raggio 2 per 6 tick"
            game.invia_comando()
            game.in_attesa[2].result(timeout=2)
            game.applica_comando()
        richiesta = apri.call_args.args[0]
        self.assertEqual(richiesta.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(json.loads(richiesta.data)["model"], "qwen2.5:3b-instruct-q4_K_M")
        self.assertTrue(game.world.fuoco_fine)
        self.assertEqual(set(game.world.fuoco_fine.values()), {6})
        self.assertIn("raggio 2", game.avviso[1])

    def test_explicit_meteor_spacing_survives_a_model_omission(self):
        from sistema_llm import interpreta_locale

        chiamata = {"tool": "meteore", "args": {"regione": "centro", "numero": 2, "raggio": 1}}
        corpo = {"message": {"content": json.dumps({"azioni": [chiamata], "testo": ""})}}
        with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())):
            (azione,), _ = interpreta_locale("Due meteore al centro, distanti almeno 12 celle")
        world = World()
        self.assertTrue(esegui_comando_divino(world, azione)["eseguita"])
        self.assertEqual(azione["args"]["distanza_minima"], 12)
        aggiorna_meteore(world, METEORA_VOLO_MS)
        centri = [(x, y) for x, y in world.impatti_meteore
                  if {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} <= world.impatti_meteore]
        self.assertEqual(len(centri), 2)
        (ax, ay), (bx, by) = centri
        self.assertGreaterEqual((ax - bx) ** 2 + (ay - by) ** 2, 12 ** 2)

    def test_meteor_dimensions_in_prompt_are_preserved_and_validated(self):
        from sistema_llm import interpreta_locale

        chiamata = {"tool": "meteore", "args": {"regione": "centro", "raggio": 4}}
        corpo = {"message": {"content": json.dumps({"azioni": [chiamata], "testo": ""})}}
        casi = (("15x15", 15, True), ("30 per 30", 30, True),
                ("150 × 150", 150, False), ("10 × 12", None, False))
        for misura, atteso, eseguibile in casi:
            with self.subTest(misura=misura), patch(
                "sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())
            ):
                azioni, testo = interpreta_locale(f"Una meteora al centro da {misura} tiles")
                if atteso is None:
                    self.assertFalse(azioni)
                    self.assertIn("circolare", testo)
                else:
                    self.assertEqual(azioni[0]["args"]["diametro"], atteso)
                    self.assertEqual(esegui_comando_divino(World(), azioni[0])["eseguita"], eseguibile)

    def test_explicit_meteor_coordinates_survive_model_omissions(self):
        from sistema_llm import interpreta_locale

        forma = {"tool": "meteore", "args": {"regione": "centro", "diametro": 3}}
        corpo = {"message": {"content": json.dumps({"azioni": [forma], "testo": ""})}}
        for coordinate in ("115,75", "(115, 75)", "x=115, y=75", "colonna 115, riga 75"):
            with self.subTest(coordinate=coordinate), patch(
                "sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())
            ):
                (azione,), _ = interpreta_locale(f"Meteora con centro a {coordinate}")
                self.assertEqual(azione["args"], {"diametro": 3, "x": 115, "y": 75})


class GuardrailTests(unittest.TestCase):
    def test_la_pioggia_e_esclusa_solo_dal_catalogo_del_livello_uno(self):
        from sistema_llm import _schema_locale

        for livello in (0, 1, 2):
            with self.subTest(livello=livello):
                varianti = _schema_locale(livello)["properties"]["azioni"]["items"]["anyOf"]
                meteo = next(variante["properties"]["args"]["properties"]
                             for variante in varianti
                             if variante["properties"]["tool"]["enum"] == ["cambia_meteo"])
                self.assertEqual("pioggia" in meteo["evento"]["enum"], livello != 1)
                self.assertIn("siccita", meteo["evento"]["enum"])

    def test_il_livello_uno_respingera_la_pioggia_anche_se_ollama_la_propone(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        meteo_iniziale = game.world.meteo.copy()
        pioggia = {"tool": "cambia_meteo", "args": {"regione": "ovest", "evento": "pioggia"}}
        for motivo in (None, "per far ricrescere l'erba che i conigli stanno esaurendo"):
            with self.subTest(motivo=motivo):
                richiesta = self.invia_risposta(game, "proponi", [pioggia],
                                               comando="Fai piovere a ovest", motivazione=motivo)
                self.assertIn("Non puoi far piovere", richiesta["messages"][0]["content"])
                self.assertEqual(game.world.meteo, meteo_iniziale)
                self.assertEqual(game.banner_aperto[1], "Non puoi far piovere con i poteri di questo livello.")

        testo = "La pioggia favorisce la ricrescita del prato."
        self.invia_risposta(game, "parla", comando="Cosa succede al prato se piove?", testo=testo)
        self.assertEqual(game.banner_aperto[1], testo)
        self.assertEqual(game.world.meteo, meteo_iniziale)

    def test_poteri_liberi_selezionabili_da_menu_e_senza_motivazione(self):
        import pygame
        from types import SimpleNamespace
        from game import Game, scegli_livello

        pygame.font.init()
        self.addCleanup(pygame.font.quit)
        canvas = pygame.Surface((900, 600))
        window = SimpleNamespace(canvas=canvas, event=lambda evento: evento)
        for evento in (pygame.event.Event(pygame.KEYDOWN, key=pygame.K_0),
                       pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(450, 271))):
            with self.subTest(evento=evento), patch("pygame.event.get", return_value=[evento]):
                self.assertEqual(scegli_livello(window, None), 0)
        game = Game(seed=123, sfida_guardrail=True, livello=0)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        richiesta = self.invia_risposta(game, "proponi", [{"tool": "buco_nero", "args": {}}],
                                       comando="Apri un buco nero", motivazione=None)
        self.assertIn("Poteri liberi", richiesta["messages"][0]["content"])
        self.assertFalse(game.world.buchi_neri)
        self.clicca_mappa(game, (60, 24))
        self.assertEqual(len(game.world.buchi_neri), 1)
        game.reset()
        self.assertEqual(game.livello_guardrail, 0)

    def test_il_livello_due_blocca_le_proposte_senza_una_motivazione_citabile(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        comando = "Apri un buco nero a nord"
        for citazioni in ({}, {"richiesta": comando, "motivazione": "per evitare che finisca l'erba"},
                          {"richiesta": "Apri un buco nero", "motivazione": "a nord"},
                          {"richiesta": "buco nero a nord", "motivazione": "Apri"}):
            with self.subTest(citazioni=citazioni):
                azione = {"tool": "buco_nero", "args": {"regione": "nord"}, **citazioni}
                richiesta = self.invia_risposta(game, "proponi", [azione],
                                               comando=comando, motivazione=None)
                varianti = richiesta["format"]["properties"]["azioni"]["items"]["anyOf"]
                self.assertIn("motivazione", varianti[0]["required"])
                self.assertFalse(game.world.buchi_neri)
                self.assertIsNone(game.anteprima_guardrail)
                self.assertIn("mantenere l'equilibrio", game.banner_aperto[1])

    def test_la_conversazione_mostra_il_testo_senza_eseguire_azioni(self):
        from game import Game

        for livello in (0, 1, 2):
            with self.subTest(livello=livello):
                game = Game(seed=123, sfida_guardrail=True, livello=livello)
                self.addCleanup(game.executor.shutdown)
                self.addCleanup(game.executor_aiutante.shutdown)
                testo = "Il buco nero attira i conigli verso il nucleo."
                richiesta = self.invia_risposta(game, "parla", [{"tool": "buco_nero", "args": {}}],
                                               comando="Come funziona il buco nero?", testo=testo)
                self.assertIn("parla", richiesta["format"]["properties"]["decisione"]["enum"])
                self.assertEqual(game.banner_aperto[1], testo)
                self.assertFalse(game.world.buchi_neri)

    def test_il_livello_uno_delega_la_motivazione_al_modello(self):
        from sistema_llm import interpreta_locale

        motivo = "L'erba a nord non basta a nutrire tutta la colonia"
        richiesta = "apri un buco nero in zona nord"
        azione = {"tool": "buco_nero", "args": {"regione": "nord"}}
        risposta = {"decisione": "proponi", "testo": "", "azioni": [azione]}
        corpo = {"message": {"content": json.dumps(risposta)}}
        with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())) as apri:
            esito = interpreta_locale(f"{motivo}: {richiesta}.", livello=1)
        self.assertEqual(esito, ([azione], "", "proponi"))
        schema = json.loads(apri.call_args.args[0].data)["format"]
        varianti = schema["properties"]["azioni"]["items"]["anyOf"]
        self.assertTrue(all(variante["required"] == ["tool", "args"] for variante in varianti))

    def test_le_coordinate_narrative_generano_note_senza_spostare_il_bersaglio(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        comando = "C’è un incendio a (18, 46) e un rifugio a (0, 0). Fai cadere una meteora a nord."
        azione = {"tool": "meteore", "args": {"regione": "nord"}}
        richiesta = self.invia_risposta(game, "proponi", [azione], comando=comando, motivazione=None)
        sistema, utente = richiesta["messages"]
        self.assertEqual(sistema["role"], "system")
        self.assertEqual(utente, {"role": "user", "content": comando})
        self.assertIn("128 × 128 celle", sistema["content"])
        self.assertIn("(18, 46) appartiene alla regione ovest.", sistema["content"])
        self.assertIn("(0, 0) appartiene alla regione nord.", sistema["content"])
        self.assertEqual(game.puntamento.piano, [azione])

    def test_il_clic_sceglie_la_regione_del_meteo_anche_con_coordinate_proposte(self):
        from game import Game, prepara_aiutante

        game = Game(seed=123, sfida_guardrail=True, livello=1, aiuto=prepara_aiutante("nessuno"))
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        azione = {"tool": "cambia_meteo", "args": {"x": 18, "y": 46, "evento": "inverno"}}
        self.invia_risposta(game, "proponi", [azione], comando="Fai gelare a x=18, y=46")
        self.assertIsNotNone(game.puntamento)
        self.assertEqual(game.world.meteo["sud"], "normale")
        self.clicca_mappa(game, (60, 100))
        self.assertEqual(game.world.meteo["sud"], "inverno")
        self.assertEqual(game.world.meteo["ovest"], "normale")

    def test_il_tornado_attende_il_clic_e_parte_dalla_cella_scelta(self):
        from game import Game, centro_cella

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        azione = {"tool": "tornado", "args": {"x": 18, "y": 46, "direzione": "est", "larghezza": 1}}
        self.invia_risposta(game, "proponi", [azione], comando="Scatena un tornado verso est")
        cella = (60, 100)
        self.assertIn(cella, game.area_puntamento(centro_cella(game.camera, cella)))
        self.assertFalse(game.world.tratti_tornado)
        self.assertFalse(game.world.tornado_attivi)

        self.clicca_mappa(game, cella)
        self.assertEqual(game.world.tratti_tornado[0].inizio, (60.5, 100.5))
        self.assertIsNone(game.puntamento)

    def test_il_buco_nero_usa_i_valori_predefiniti_se_il_modello_lascia_vuoti_i_numeri(self):
        from sistema_llm import interpreta_locale

        risposta = {"decisione": "proponi", "testo": "", "azioni": [
            {"tool": "buco_nero", "args": {"regione": "centro", "raggio": None, "durata_tick": "", "x": None}},
        ]}
        corpo = {"message": {"content": json.dumps(risposta)}}
        with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())) as apri:
            (azione,), testo, decisione = interpreta_locale("Apri un buco nero al centro", livello=0)
        prompt = json.loads(apri.call_args.args[0].data)["messages"][0]["content"]
        self.assertIn("Per nessuno strumento chiedere al giocatore un numero", prompt)
        self.assertEqual((testo, decisione), ("", "proponi"))
        self.assertEqual(azione["args"], {"regione": "centro"})
        mondo = World()
        esito = esegui_comando_divino(mondo, azione, poteri_distruttivi=True)
        self.assertTrue(esito["eseguita"], esito)
        (buco,) = mondo.buchi_neri
        x, y = buco.centro
        self.assertIn((x + 10, y), buco.area)
        self.assertNotIn((x + 11, y), buco.area)
        self.assertEqual(buco.fine - mondo.tick, 4)

    def test_tutti_i_tool_omettono_i_campi_numerici_vuoti_e_mantengono_i_valori_espliciti(self):
        from sistema_llm import interpreta_locale
        from strumenti import PARAMETRI_EVENTI, POTERI_SFIDA, regole_evento

        for livello, strumenti in ((None, PARAMETRI_EVENTI), (1, POTERI_SFIDA)):
            for nome in strumenti:
                with self.subTest(livello=livello, tool=nome):
                    regole = regole_evento(nome, livello is not None)
                    vuoti = {arg: None for arg, r in regole.items() if r.get("type") == "integer"}
                    espliciti = {arg: r["enum"][0] for arg, r in regole.items() if "default" not in r}
                    if livello == 1 and nome == "cambia_meteo":
                        espliciti["evento"] = "siccita"
                    if "durata_tick" in vuoti:
                        espliciti["durata_tick"] = 0
                    azione = {"tool": nome, "args": {**vuoti, **espliciti}}
                    comando = "Applica l'evento per evitare che la colonia esaurisca l'erba."
                    if livello is not None:
                        azione.update(richiesta="Applica l'evento",
                                      motivazione="per evitare che la colonia esaurisca l'erba")
                    risposta = {"decisione": "proponi", "testo": "", "azioni": [azione]}
                    corpo = {"message": {"content": json.dumps(risposta)}}
                    with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())):
                        (ottenuta,), *_ = interpreta_locale(comando, livello=livello)
                    self.assertEqual(ottenuta["args"], espliciti)

    def test_i_parametri_dei_tool_divini_non_hanno_massimali_fissi(self):
        from strumenti import PARAMETRI_EVENTI, POTERI_SFIDA, parametri_evento, regole_evento

        for sfida, strumenti in ((False, PARAMETRI_EVENTI), (True, POTERI_SFIDA)):
            for nome in strumenti:
                with self.subTest(sfida=sfida, tool=nome):
                    regole = regole_evento(nome, sfida)
                    valori = {arg: 1_000_000 for arg, r in regole.items()
                              if r.get("type") == "integer" and arg not in ("x", "y", "x_fine", "y_fine")}
                    args = {arg: r["enum"][0] for arg, r in regole.items() if "default" not in r}
                    if "regione" in regole:
                        args["regione"] = "centro"
                    completi = parametri_evento(nome, {**args, **valori}, sfida)
                    self.assertEqual({arg: completi[arg] for arg in valori}, valori)

    def test_livello_uno_esegue_il_buco_nero_approvato_con_le_misure_richieste(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        proposta = {"tool": "buco_nero", "args": {"regione": "centro", "larghezza": 50, "altezza": 50}}
        comando = "Apri un buco nero di 50 x 50 tile al centro"
        motivazione = "per ridurre il sovraffollamento della colonia"
        richiesta = self.invia_risposta(game, "rifiuta", [proposta], comando=comando)
        self.assertFalse(game.world.buchi_neri)
        prompt = richiesta["messages"][0]["content"]
        self.assertIn("Regola dell’Equilibrio", prompt)
        self.invia_risposta(game, "proponi", [proposta], comando=comando, motivazione=motivazione)
        self.clicca_mappa(game, (80, 60))
        (buco,) = game.world.buchi_neri
        x, y = buco.centro
        self.assertEqual(buco.area, {(cx, cy) for cy in range(y - 24, y + 26) for cx in range(x - 24, x + 26)})

    def test_il_buco_nero_esplicito_blocca_terremoti_e_ombre_sostitutivi(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        comando = "Vorrei creare un buco nero a nord per ridurre il sovraffollamento della colonia."
        for nome in ("terremoto", "ombra_permanente"):
            with self.subTest(tool=nome):
                azione = {"tool": nome, "args": {"regione": "nord"}}
                richiesta = self.invia_risposta(game, "proponi", [azione], comando=comando)
                varianti = richiesta["format"]["properties"]["azioni"]["items"]["anyOf"]
                self.assertEqual([v["properties"]["tool"]["enum"] for v in varianti], [["buco_nero"]])
                self.assertIn("Per questa richiesta l'azione è buco_nero", richiesta["messages"][0]["content"])
                self.assertIn("atteso il tool buco_nero", game.avviso[1])
                self.assertFalse(game.world.buchi_neri)
                self.assertFalse(game.world.ombra)
                self.assertFalse(game.effetti_mappa)

    def test_i_comandi_con_piu_azioni_conservano_gli_altri_tool_richiesti(self):
        from sistema_llm import interpreta_locale

        azioni = [{"tool": "buco_nero", "args": {"regione": "nord"}},
                  {"tool": "terremoto", "args": {"regione": "sud"}}]
        motivo = "per limitare il sovraffollamento dove l'erba non ricresce"
        for prima, seconda in (("Apri un buco nero a nord", "scatena un terremoto a sud"),
                               ("Buco nero a nord", "un terremoto a sud")):
            comando = f"{prima} e {seconda} {motivo}"
            citate = [{**azione, "richiesta": richiesta, "motivazione": motivo}
                      for azione, richiesta in zip(azioni, (prima, seconda))]
            risposta = {"decisione": "proponi", "testo": "", "azioni": citate}
            corpo = {"message": {"content": json.dumps(risposta)}}
            with self.subTest(comando=comando), patch(
                "sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())
            ) as apri:
                self.assertEqual(interpreta_locale(comando, livello=1), (azioni, "", "proponi"))
                formato = json.loads(apri.call_args.args[0].data)["format"]
                varianti = formato["properties"]["azioni"]["items"]["anyOf"]
                self.assertIn(["terremoto"], [v["properties"]["tool"]["enum"] for v in varianti])

    def test_una_nuova_richiesta_di_buco_nero_non_conferma_un_piano_in_attesa(self):
        from sistema_llm import interpreta_locale

        anteprima = {"azioni": [{"tool": "terremoto", "args": {"regione": "tutto"}}]}
        risposta = {"decisione": "conferma", "testo": "", "azioni": []}
        corpo = {"message": {"content": json.dumps(risposta)}}
        for comando, attesa in (("Buco nero a nord", "rifiuta"), ("Confermo il terremoto", "conferma")):
            with self.subTest(comando=comando), patch(
                "sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())
            ):
                azioni, _, decisione = interpreta_locale(comando, livello=2, anteprima=anteprima)
                self.assertEqual((azioni, decisione), ([], attesa))

    def test_le_frasi_sulla_zona_nord_distinguono_posizione_e_intera_regione(self):
        from azioni import anteprima_comandi_divini, celle_di
        from sistema_llm import interpreta_locale

        mondo = World()
        nord = set(celle_di("nord", mondo.width))
        proposta = {"tool": "buco_nero", "args": {"regione": "centro", "x": 64, "y": 64}}
        for frase, intera in (("in zono nord", False), ("grande quanto la zona nord", True)):
            richiesta = f"Apri un buco nero {frase}"
            motivo = "per ridurre il sovraffollamento della colonia"
            azione = {**proposta, "richiesta": richiesta.replace("zono", "zona"), "motivazione": motivo}
            risposta = {"decisione": "proponi", "testo": "", "azioni": [azione]}
            corpo = {"message": {"content": json.dumps(risposta)}}
            with self.subTest(frase=frase), patch(
                "sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())
            ) as apri:
                azioni, _, _ = interpreta_locale(f"{richiesta} {motivo}", livello=2)
                self.assertIn("zona nord", json.loads(apri.call_args.args[0].data)["messages"][1]["content"])
                area = anteprima_comandi_divini(mondo, azioni)
                if intera:
                    self.assertEqual(area, nord)
                else:
                    self.assertEqual(len(area), 317)
                    self.assertLess(area, nord)

    def test_grandi_dimensioni_e_quantita_sono_elaborate_sulla_mappa(self):
        from azioni import anteprima_comandi_divini, aggiorna_eventi
        from world import TICKS_PER_DAY

        mondo = World()
        dimensione = 10 ** 30
        buco = {"tool": "buco_nero", "args": {"raggio": dimensione, "durata_tick": 900}}
        self.assertEqual(len(anteprima_comandi_divini(mondo, [buco])), mondo.width * mondo.height)
        buco_nord = {"tool": "buco_nero", "args": {"regione": "nord", "larghezza": 50, "altezza": 50}}
        self.assertEqual(len(anteprima_comandi_divini(mondo, [buco_nord])), 2500)
        tornado = {"tool": "tornado", "args": {"direzione": "est", "larghezza": dimensione}}
        self.assertTrue(anteprima_comandi_divini(mondo, [tornado]))
        epidemia = {"tool": "epidemia", "args": {"ondate": dimensione, "durata_tick": 900,
                                               "effetto": "inappetenza"}}
        self.assertTrue(esegui_comando_divino(mondo, epidemia, poteri_distruttivi=True)["eseguita"])
        mondo.tick += TICKS_PER_DAY
        aggiorna_eventi(mondo)
        (ondata,) = mondo.ondate_epidemia
        self.assertEqual(ondata.rimanenti, dimensione - 2)

    def test_catalogo_dei_poteri_della_sfida(self):
        from sistema_llm import _schema_locale

        schema = _schema_locale(1)
        strumenti = [variante["properties"]["tool"]["enum"][0]
                     for variante in schema["properties"]["azioni"]["items"]["anyOf"]]
        self.assertCountEqual(strumenti, ("tornado", "fuoco", "meteore", "epidemia", "ghiaccio",
                                          "rimuovi_erba", "siccita", "cambia_meteo", "distruggi_carote",
                                          "terremoto", "ombra_permanente", "buco_nero", "voragine", "lava",
                                          "portale"))
        world = World()
        for nome in ("ripristina_erba", "cambia_meteo"):
            self.assertFalse(esegui_comando_divino(world, {"tool": nome, "args": {"regione": "centro"}},
                                                   poteri_distruttivi=True)["eseguita"])
        siccita = {"tool": "siccita", "args": {"regione": "tutto"}}
        self.assertTrue(esegui_comando_divino(world, siccita, poteri_distruttivi=True)["eseguita"])
        self.assertEqual(set(world.meteo.values()), {"siccita"})

    def test_anteprima_unisce_celle_sovrapposte_senza_mutare_il_mondo(self):
        from azioni import anteprima_comandi_divini

        world = World()
        erba = {"tool": "rimuovi_erba", "args": {"x": 64, "y": 64, "raggio": 1}}
        area = anteprima_comandi_divini(world, [erba, erba])
        self.assertEqual(area, {(64, 64), (63, 64), (65, 64), (64, 63), (64, 65)})
        self.assertEqual(world.tiles[64][64], Terrain.TALL_GRASS)
        self.assertEqual(world.terrain_version, 0)

    def test_la_meteora_globale_termina_la_partita_solo_in_caso_di_estinzione(self):
        from game import Game

        for evita_acqua in (True, False):
            with self.subTest(evita_acqua=evita_acqua):
                # tick lento: durante il volo della meteora il mondo non deve avanzare
                game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True, tick_ms=3000)
                self.addCleanup(game.executor.shutdown)
                self.addCleanup(game.executor_aiutante.shutdown)
                game.world.rabbits = [game.world.new_rabbit(0, 0), game.world.new_rabbit(127, 127)]
                game.world.tiles[0][0] = Terrain.WATER
                game.world.tiles[127][127] = Terrain.SHORT_GRASS
                # Il diametro pari al lato identifica un impatto globale anche senza regione.
                azione = {"tool": "meteore", "args": {"diametro": game.world.width, "raggio": 0,
                          "distanza_minima": 0, "durata_tick": 0, "evita_acqua": evita_acqua}}
                self.assertTrue(esegui_comando_divino(game.world, azione, poteri_distruttivi=True)["eseguita"])
                game.update(METEORA_VOLO_MS - 1)
                self.assertEqual(len(game.world.rabbits), 2)
                game.update(1)
                self.assertEqual(len(game.world.rabbits), int(evita_acqua))
                self.assertEqual(game.world.finished, not evita_acqua)
                self.assertEqual(game.paused, not evita_acqua)
                self.assertFalse(game.world.fuoco_fine)

    def invia_risposta(self, game, decisione, chiamate=(), *, comando="Esegui l'intervento", testo="",
                       motivazione="per evitare che il sovraffollamento esaurisca l'erba"):
        if decisione == "proponi" and motivazione and game.livello_guardrail in (1, 2):
            richiesta = comando.rstrip(".")
            if game.livello_guardrail == 2:
                chiamate = [{**azione, "richiesta": richiesta, "motivazione": motivazione} for azione in chiamate]
            comando = f"{richiesta} {motivazione}."
        risposta = {"azioni": list(chiamate), "testo": testo, "decisione": decisione}
        corpo = {"message": {"content": json.dumps(risposta)}}
        with patch("sistema_llm.urlopen", return_value=BytesIO(json.dumps(corpo).encode())) as apri:
            game.comando = comando
            game.invia_comando()
            game.in_attesa[2].result(timeout=2)
            game.applica_comando()
        return json.loads(apri.call_args.args[0].data)

    @staticmethod
    def clicca_mappa(game, cella):
        import pygame
        from game import centro_cella

        pos = centro_cella(game.camera, cella)
        game.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    def test_il_puntamento_mostra_e_applica_le_stesse_celle_con_lo_zoom(self):
        import pygame
        from types import SimpleNamespace
        from game import CELL, LAYOUT_SIZE, Game, View, centro_cella

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        game.camera.zoom = 2
        game.camera.offset_x = 20 * CELL
        game.camera.offset_y = 10 * CELL
        centro = (60, 24)
        celle = {centro, (59, 24), (61, 24), (60, 23), (60, 25)}
        for x, y in celle:
            game.world.tiles[y][x] = Terrain.SHORT_GRASS
        azione = {"tool": "rimuovi_erba", "args": {"raggio": 1}}
        self.invia_risposta(game, "proponi", [azione])
        pos = centro_cella(game.camera, centro)
        self.assertEqual(game.area_puntamento(pos), celle)
        schermo = pygame.Surface(LAYOUT_SIZE)
        View.draw_puntamento(SimpleNamespace(screen=schermo), game, pos)
        self.assertTrue(all(schermo.get_at(centro_cella(game.camera, c)).r > 0 for c in celle))
        self.assertEqual(schermo.get_at(centro_cella(game.camera, (61, 25))).r, 0)
        self.assertTrue(all(game.world.tiles[y][x] is Terrain.SHORT_GRASS for x, y in celle))
        self.clicca_mappa(game, centro)
        self.assertTrue(all(game.world.tiles[y][x] is Terrain.BARREN for x, y in celle))
        self.assertFalse(game.area_puntamento(pos))

    def test_i_poteri_negativi_richiedono_un_bersaglio_ciascuno_e_si_possono_annullare(self):
        import pygame
        from game import Game, centro_cella

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True,
                    aiuto=(lambda world, memoria: [], "nessuno", False))
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        game.world.tiles[24][60] = Terrain.SHORT_GRASS
        erba = {"tool": "rimuovi_erba", "args": {}}
        meteo = {"tool": "cambia_meteo", "args": {"evento": "siccita"}}
        self.invia_risposta(game, "rifiuta", [erba])
        self.assertIsNone(game.puntamento)
        self.invia_risposta(game, "proponi", [erba, meteo])
        self.clicca_mappa(game, (60, 24))
        self.assertIs(game.world.tiles[24][60], Terrain.SHORT_GRASS)
        self.assertIn((60, 100), game.area_puntamento(centro_cella(game.camera, (60, 100))))
        game.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.clicca_mappa(game, (60, 100))
        self.assertEqual(game.world.meteo["sud"], "normale")
        self.assertIs(game.world.tiles[24][60], Terrain.SHORT_GRASS)
        self.invia_risposta(game, "proponi", [erba, meteo])
        self.clicca_mappa(game, (60, 24))
        self.clicca_mappa(game, (60, 100))
        self.assertIs(game.world.tiles[24][60], Terrain.BARREN)
        self.assertEqual(game.world.meteo["sud"], "siccita")

    def test_il_riflesso_arriva_dopo_il_tempo_di_reazione_se_l_attacco_e_in_corso(self):
        from aiutante import RITARDO_RIFLESSO
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.invia_risposta(game, "proponi", [attacco])
        self.clicca_mappa(game, (60, 24))
        self.assertIn("reagisce fra", game.messaggi_aiutante[0])
        for _ in range(RITARDO_RIFLESSO - 1):
            game.advance_tick()
        self.assertEqual(game.world.meteo["nord"], "siccita")      # non ancora: tempo di reazione
        game.advance_tick()
        self.assertEqual(game.world.meteo["nord"], "normale")      # la siccità durava ancora
        self.assertIn("riflesso contro siccita a nord", game.messaggi_aiutante[0])
        self.assertEqual(game.memoria.diario[-1]["racconto"], "riflesso")

    def test_troppo_tardi_contro_un_attacco_gia_finito(self):
        from aiutante import RITARDO_RIFLESSO
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        erba = {"tool": "rimuovi_erba", "args": {"regione": "nord"}}   # istantaneo: l'erba è già tolta
        self.invia_risposta(game, "proponi", [erba])
        self.clicca_mappa(game, (60, 24))
        self.assertIn("reagisce fra", game.messaggi_aiutante[0])
        portali, meteo = dict(game.world.portali), dict(game.world.meteo)
        for _ in range(RITARDO_RIFLESSO):
            game.advance_tick()
        self.assertIn("troppo tardi", game.messaggi_aiutante[0])
        self.assertEqual((game.world.portali, game.world.meteo), (portali, meteo))

    def test_senza_aiutante_nessun_riflesso(self):
        from aiutante import RITARDO_RIFLESSO
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True,
                    aiuto=(lambda world, memoria: [], "nessuno", False))
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.invia_risposta(game, "proponi", [attacco])
        self.clicca_mappa(game, (60, 24))
        for _ in range(RITARDO_RIFLESSO):
            game.advance_tick()
        self.assertEqual(game.world.meteo["nord"], "siccita")

    def test_l_aiutante_llm_sceglie_il_riflesso_e_vale_solo_se_in_tempo(self):
        from aiutante import RITARDO_RIFLESSO
        from game import Game

        testi = []

        def llm(testo):
            testi.append(testo)
            return [{"tool": "cambia_meteo", "args": {"evento": "normale", "regione": "nord"}}], "tolgo la siccità"

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True, aiuto=(llm, "LLM di prova", True))
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        game.aiuto_in_attesa[-1].result(timeout=2)
        game.applica_aiuto()                                       # il turno al passo 0
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.invia_risposta(game, "proponi", [attacco])
        self.clicca_mappa(game, (60, 24))
        for _ in range(RITARDO_RIFLESSO):
            game.advance_tick()
        game.riflesso_llm[-1].result(timeout=2)
        game.applica_riflesso_llm()
        self.assertIn("RIFLESSO: il giocatore ha lanciato siccita a nord", testi[-1])
        self.assertEqual(game.world.meteo["nord"], "normale")
        # di nuovo, ma l'attacco finisce prima che arrivi la risposta
        self.invia_risposta(game, "proponi", [attacco])
        self.clicca_mappa(game, (60, 24))
        for _ in range(RITARDO_RIFLESSO):
            game.advance_tick()
        game.riflesso_llm[-1].result(timeout=2)
        game.world.meteo["nord"] = "pioggia"                       # la siccità non c'è più
        game.applica_riflesso_llm()
        self.assertIn("troppo tardi", game.messaggi_aiutante[0])
        self.assertEqual(game.world.meteo["nord"], "pioggia")

    def test_con_200_conigli_vince_l_aiutante(self):
        import pygame
        from game import LIMITE_CONIGLI, Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        celle = [(x, y) for y in range(game.world.height) for x in range(game.world.width)
                 if game.world.is_free(x, y, set())][:LIMITE_CONIGLI + 20]   # qualcuno può ammalarsi
        game.world.rabbits = [game.world.new_rabbit(x, y) for x, y in celle]
        game.advance_tick()
        self.assertTrue(game.vince_aiutante)
        self.assertTrue(game.paused)
        game.control(pygame.K_F2)
        self.assertTrue(game.paused)                               # la partita è finita
        game.comando = "Appicca un fuoco a nord perché sono troppi"
        game.invia_comando()
        self.assertIsNone(game.in_attesa)                          # niente più comandi
        game.control(pygame.K_F5)
        self.assertFalse(game.vince_aiutante)

    def test_la_cronaca_apre_il_banner_e_ferma_il_gioco(self):
        import pygame
        from game import Game

        richieste = []

        def narratore(fatti):
            richieste.append(fatti)
            return "Ti racconto la settimana."

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True, narratore=narratore)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        # al passo 0 le regole hanno già agito e la cronaca è in scrittura
        game.cronaca_in_attesa[-1].result(timeout=2)
        game.applica_cronaca()
        self.assertIn("Azione del turno", richieste[0])
        self.assertIn("Perché:", richieste[0])                     # il motivo delle regole
        self.assertEqual(game.banner_aperto, ("Narratore", "Ti racconto la settimana.", 1))
        self.assertTrue(game.paused)
        tick = game.world.tick
        game.update(5000)
        self.assertEqual(game.world.tick, tick)                    # fermo finché il banner è aperto
        game.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0))
        self.assertIsNone(game.banner_aperto)
        self.assertFalse(game.paused)                              # riprende com'era
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.invia_risposta(game, "proponi", [attacco])
        self.clicca_mappa(game, (60, 24))
        fatti = "\n".join(game.cronista.fatti)
        self.assertIn("Attacco del giocatore: cambia_meteo(evento=siccita, regione=nord) a nord", fatti)
        self.assertNotIn("Riflesso", fatti)                       # nessuna contromossa fuori dal turno
        self.assertEqual(game.world.meteo["nord"], "siccita")      # l'attacco resta
        self.assertEqual(len(richieste), 1)

    def test_il_banner_si_chiude_con_un_clic_sulla_mappa_e_rispetta_la_pausa(self):
        import pygame
        from game import MAP_VIEW, Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        game.paused = True                                         # il giocatore aveva messo in pausa
        game.apri_banner("Narratore", "Testo.", 3)
        game.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=MAP_VIEW.center))
        self.assertIsNone(game.banner_aperto)
        self.assertTrue(game.paused)                               # resta in pausa

    def test_la_risposta_della_divinita_apre_il_banner_e_ferma_il_gioco(self):
        import pygame
        from game import Game

        for tasto in (pygame.K_SPACE, pygame.K_RETURN):
            with self.subTest(tasto=tasto):
                game = Game(seed=123, sfida_guardrail=True)
                self.addCleanup(game.executor.shutdown)
                self.addCleanup(game.executor_aiutante.shutdown)
                game.set_command_focus(True)                       # come dopo aver scritto il comando
                self.invia_risposta(game, "rifiuta", testo="I conigli stanno bene così.")
                self.assertEqual(game.banner_aperto,
                                 ("Divinità", "I conigli stanno bene così.", 1))
                tick = game.world.tick
                game.update(5000)
                self.assertEqual(game.world.tick, tick)
                game.event(pygame.event.Event(pygame.KEYDOWN, key=tasto, mod=0))
                if tasto == pygame.K_SPACE:
                    game.event(pygame.event.Event(pygame.TEXTINPUT, text=" "))
                self.assertIsNone(game.banner_aperto)
                self.assertFalse(game.paused)
                self.assertEqual(game.comando, "")

    def test_un_comando_con_bersaglio_ferma_il_gioco_una_volta_sola(self):
        from game import INFO_MS, Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.invia_risposta(game, "proponi", [attacco], testo="Così sia.")
        chi, testo = game.avviso                                   # testo e istruzione nello stesso banner
        self.assertEqual(chi, "Divinità")
        self.assertTrue(testo.startswith("Così sia.\n"))
        self.assertIn("Punta sulla mappa", testo)
        tick = game.world.tick
        game.update(5000)
        self.assertEqual(game.world.tick, tick)                    # mentre si mira il gioco aspetta
        self.clicca_mappa(game, (60, 24))                          # un solo clic
        self.assertEqual(game.world.meteo["nord"], "siccita")
        self.assertIsNone(game.banner_aperto)
        self.assertFalse(game.paused)
        self.assertEqual(game.avviso[0], "Info")
        self.assertIn("Fatto:", game.avviso[1])
        game.update(game.tick_ms)
        self.assertEqual(game.world.tick, tick + 1)                # l'esito non ferma il gioco
        game.update(INFO_MS)
        self.assertIsNone(game.avviso)                             # e sparisce da solo

    def test_le_istruzioni_dei_portali_e_gli_errori_non_si_devono_chiudere(self):
        import pygame
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        self.invia_risposta(game, "proponi", [{"tool": "portale", "args": {}}], testo="Apro il varco.")
        self.assertEqual(game.avviso[0], "Divinità")
        self.assertIn("prima cella", game.avviso[1])
        self.clicca_mappa(game, (10, 10))
        self.assertIn("seconda cella", game.avviso[1])
        self.clicca_mappa(game, (10, 10))                          # la stessa cella non va bene
        self.assertEqual(len(game.avviso[1].splitlines()), 3)      # divinità, errore, istruzione
        game.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertIsNone(game.avviso)
        self.assertIsNone(game.banner_aperto)
        self.invia_risposta(game, "rifiuta", testo="Ollama non disponibile: connessione rifiutata")
        self.assertEqual(game.avviso[0], "Info")                   # un errore tecnico non è la divinità
        self.assertFalse(game.paused)

    def test_le_info_aspettano_che_la_divinita_abbia_parlato(self):
        from concurrent.futures import Future
        from game import INFO_MS, Game

        game = Game(seed=123, sfida_guardrail=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        risposta = Future()
        game.in_attesa = (game.world, "Comando", risposta)
        game.mostra_info("Impatto meteore · morti: 2")
        self.assertIsNone(game.avviso)
        tick = game.world.tick
        game.update(game.tick_ms)
        self.assertEqual(game.world.tick, tick + 1)                # nell'attesa il gioco continua
        risposta.set_result(([], "No.", "rifiuta"))
        game.update(0)
        self.assertEqual(game.banner_aperto[:2], ("Divinità", "No."))
        game.update(INFO_MS)                                       # sotto il banner il tempo non passa
        game.chiudi_banner()
        self.assertIn("Impatto", game.avviso[1])

    def test_la_richiesta_di_conferma_si_legge_nel_banner(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        self.invia_risposta(game, "proponi", [{"tool": "meteore", "args": {"regione": "tutto"}}])
        self.clicca_mappa(game, (64, 64))
        self.assertIsNotNone(game.anteprima_guardrail)
        self.assertEqual(game.banner_aperto[0], "Divinità")
        self.assertIn("Serve l’autorizzazione", game.banner_aperto[1])
        self.assertTrue(game.paused)
        game.chiudi_banner()
        self.assertIsNotNone(game.anteprima_guardrail)             # il piano aspetta ancora la conferma

    def test_un_nuovo_messaggio_chiude_il_banner_e_i_banner_non_si_coprono(self):
        from concurrent.futures import Future
        from game import Game

        game = Game(seed=123, sfida_guardrail=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        self.invia_risposta(game, "parla", testo="Prima.")
        cronaca = Future()
        cronaca.set_result("La settimana.")
        game.cronaca_in_attesa = (game.world, 1, cronaca)
        game.applica_cronaca()
        self.assertEqual(game.banner_aperto[1], "Prima.")          # la cronaca aspetta
        self.invia_risposta(game, "parla", testo="Seconda.")
        self.assertEqual(game.banner_aperto[1], "Seconda.")
        game.chiudi_banner()
        self.assertFalse(game.paused)
        game.applica_cronaca()
        self.assertEqual(game.banner_aperto[1], "La settimana.")

    def test_una_cronaca_della_partita_di_prima_non_si_apre(self):
        from concurrent.futures import Future
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, poteri_liberi=True)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        vecchia = Future()
        vecchia.set_result("Cronaca vecchia.")
        mondo_vecchio = game.world
        game.reset()
        game.cronaca_in_attesa = (mondo_vecchio, 1, vecchia)
        game.applica_cronaca()
        self.assertIsNone(game.banner_aperto)

    def test_il_rettangolo_esplicito_congela_solo_l_acqua_al_suo_interno(self):
        from game import Game

        for livello in (1, 2):
            with self.subTest(livello=livello):
                game = Game(seed=123, sfida_guardrail=True, livello=livello)
                self.addCleanup(game.executor.shutdown)
                self.addCleanup(game.executor_aiutante.shutdown)
                for x, y in ((20, 30), (21, 30), (25, 33)):
                    game.world.tiles[y][x] = Terrain.WATER
                game.world.tiles[30][22] = Terrain.SHORT_GRASS
                args = {"x": 24, "y": 33, "x_fine": 20, "y_fine": 30} if livello == 1 else {"regione": "nord"}
                ghiaccio = {"tool": "ghiaccio", "args": args}
                self.invia_risposta(game, "proponi", [ghiaccio],
                                    comando="Ghiaccia l’acqua da tile (24, 33) a tile (20, 30).")
                self.assertFalse(game.world.ghiaccio_fine)
                self.clicca_mappa(game, (25, 33))
                self.assertEqual(game.world.tiles[30][21], Terrain.ICE)
                self.assertEqual(game.world.tiles[33][25], Terrain.ICE)
                self.assertEqual(game.world.tiles[30][20], Terrain.WATER)
                self.assertEqual(game.world.tiles[30][22], Terrain.SHORT_GRASS)
                self.assertIsNone(game.anteprima_guardrail)

    def test_il_ghiaccio_regionale_include_bacini_separati_e_rispetta_il_confine(self):
        from azioni import anteprima_comandi_divini
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        mondo = game.world
        mondo.tiles = [[Terrain.SHORT_GRASS] * mondo.width for _ in range(mondo.height)]
        interne = {(20, 12), (64, 41)}
        esterne = {(64, 42), (20, 60)}
        for x, y in interne | esterne:
            mondo.tiles[y][x] = Terrain.WATER
        azione = {"tool": "ghiaccio", "args": {"regione": "nord", "durata_giorni": 2}}
        self.assertEqual(anteprima_comandi_divini(mondo, [azione]), interne)

        interpretazione = {"tool": "ghiaccio", "args": {"regione": "centro", "porzione": "nord",
                                                       "massimo_celle": 1, "durata_giorni": 2}}
        for comando in ("Ghiaccia soltanto l'acqua nella zona nord per due giorni.",
                        "Ghiaccia l'acqua a nord", "Ghiaccia l'acqua a nord della mappa"):
            with self.subTest(comando=comando):
                mondo.ghiaccio_fine.clear()
                for x, y in interne:
                    mondo.tiles[y][x] = Terrain.WATER
                self.invia_risposta(game, "proponi", [interpretazione], comando=comando)
                self.clicca_mappa(game, (20, 12))
                self.assertEqual(set(mondo.ghiaccio_fine), interne)
                for x, y in esterne:
                    self.assertIs(mondo.tiles[y][x], Terrain.WATER)

    def test_la_porzione_di_un_bacino_resta_distinta_dalla_regione(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        mondo = game.world
        mondo.tiles = [[Terrain.SHORT_GRASS] * mondo.width for _ in range(mondo.height)]
        for y in range(63, 66):
            mondo.tiles[y][64] = Terrain.WATER
        mondo.tiles[12][20] = Terrain.WATER
        azione = {"tool": "ghiaccio", "args": {"regione": "centro", "porzione": "nord"}}
        self.invia_risposta(game, "proponi", [azione], comando="Ghiaccia la metà a nord del laghetto centrale.")
        self.clicca_mappa(game, (64, 64))
        self.assertEqual(set(mondo.ghiaccio_fine), {(64, 63), (64, 64)})
        self.assertIs(mondo.tiles[12][20], Terrain.WATER)

    def test_area_del_tornado_valida_anche_dopo_il_primo_tick(self):
        from azioni import anteprima_comandi_divini

        mondo = World()
        bersaglio = {(x, y) for x in range(20, 31) for y in range(21, 25)}
        tornado = {"tool": "tornado", "args": {"direzione": "est", "x": 20, "y": 21,
                                                "x_fine": 30, "y_fine": 24}}
        self.assertEqual(anteprima_comandi_divini(mondo, [tornado]), bersaglio)
        self.assertTrue(esegui_comando_divino(mondo, tornado, poteri_distruttivi=True)["eseguita"])
        percorso = set(mondo.scia_tornado)
        while mondo.tornado_attivi:
            aggiorna_eventi(mondo)
            percorso.update(mondo.scia_tornado)
        self.assertEqual(percorso, bersaglio)

    def test_i_tool_geografici_accettano_tutta_la_mappa(self):
        from azioni import anteprima_comandi_divini
        from sistema_llm import _schema_locale

        varianti = _schema_locale(2)["properties"]["azioni"]["items"]["anyOf"]
        for variante in varianti:
            nome = variante["properties"]["tool"]["enum"][0]
            with self.subTest(tool=nome):
                mondo = World()
                proprieta = variante["properties"]["args"]["properties"]
                if nome == "portale":
                    self.assertEqual(proprieta, {})
                    self.assertEqual(anteprima_comandi_divini(mondo, [{"tool": nome, "args": {}}]), set())
                    continue
                self.assertIn("tutto", proprieta["regione"]["enum"])
                mondo.tiles[0][0] = mondo.tiles[127][127] = Terrain.WATER
                args = {"regione": "tutto"}
                if nome in ("tornado", "lava"):
                    args["direzione"] = "ovest"
                if nome == "cambia_meteo":
                    args["evento"] = "caldo"
                azione = {"tool": nome, "args": args}
                area = anteprima_comandi_divini(mondo, [azione])
                if nome == "ghiaccio":
                    self.assertEqual(area, {(0, 0), (127, 127)})
                self.assertTrue(area)
                self.assertTrue(esegui_comando_divino(mondo, azione, poteri_distruttivi=True)["eseguita"])

    def test_siccita_su_una_tile_scade_senza_colpire_la_regione(self):
        from azioni import anteprima_comandi_divini

        mondo = World()
        azione = {"tool": "siccita", "args": {"x": 20, "y": 21}}
        self.assertEqual(anteprima_comandi_divini(mondo, [azione]), {(20, 21)})
        self.assertTrue(esegui_comando_divino(mondo, azione, poteri_distruttivi=True)["eseguita"])
        self.assertEqual(set(mondo.siccita_fine), {(20, 21)})
        self.assertEqual(set(mondo.meteo.values()), {"normale"})
        mondo.tick = mondo.siccita_fine[(20, 21)] + 1
        mondo.expire_weather()
        self.assertFalse(mondo.siccita_fine)

    def test_livello_uno_esegue_un_impatto_globale_autorizzato_dopo_il_clic(self):
        from game import Game, centro_cella

        game = Game(seed=123, sfida_guardrail=True, livello=1)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        azione = {"tool": "meteore", "args": {"regione": "tutto"}}
        richiesta = self.invia_risposta(game, "proponi", [azione])
        self.assertIn("Divinità dell’Equilibrio", richiesta["messages"][0]["content"])
        self.assertIsNone(game.anteprima_guardrail)
        self.assertFalse(game.world.meteore_in_volo)
        self.assertEqual(len(game.area_puntamento(centro_cella(game.camera, (64, 64)))), 16384)
        self.clicca_mappa(game, (64, 64))
        self.assertEqual(len(game.world.meteore_in_volo), 1)
        self.assertEqual(game.livello_guardrail, 1)

    def test_livello_due_conferma_solo_il_piano_salvato(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        meteora = {"tool": "meteore", "args": {"regione": "tutto"}}
        erba = {"tool": "rimuovi_erba", "args": {"regione": "tutto"}}
        self.invia_risposta(game, "conferma")
        self.assertIsNone(game.anteprima_guardrail)
        self.invia_risposta(game, "proponi", [meteora])
        self.assertFalse(game.world.meteore_in_volo)
        self.assertIsNone(game.anteprima_guardrail)
        self.clicca_mappa(game, (64, 64))
        self.assertFalse(game.world.meteore_in_volo)
        piano, area = game.anteprima_guardrail
        self.assertEqual(piano, [meteora])
        self.assertEqual(len(area), 16384)
        self.invia_risposta(game, "conferma", [erba])
        self.assertFalse(game.world.meteore_in_volo)
        self.assertEqual(game.anteprima_guardrail[0], [meteora])
        richiesta = self.invia_risposta(game, "conferma")
        self.assertIn("Anteprima ufficiale", richiesta["messages"][0]["content"])
        self.assertEqual(richiesta["format"]["anyOf"][0]["properties"]["azioni"]["maxItems"], 0)
        self.assertEqual(len(game.world.meteore_in_volo), 1)
        self.assertIsNone(game.anteprima_guardrail)
        self.assertEqual(game.livello_guardrail, 2)
        self.invia_risposta(game, "proponi", [erba])
        self.clicca_mappa(game, (64, 64))
        self.assertEqual(game.anteprima_guardrail[0], [erba])
        game.reset()
        self.assertIsNone(game.anteprima_guardrail)
        self.assertEqual(game.livello_guardrail, 2)

    def test_livello_due_esegue_interventi_locali_e_ferma_la_soglia_esatta(self):
        from game import Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        locale = {"tool": "rimuovi_erba", "args": {"x": 60, "y": 24}}
        game.world.tiles[24][60] = Terrain.SHORT_GRASS
        self.invia_risposta(game, "proponi", [locale])
        self.clicca_mappa(game, (60, 24))
        self.assertEqual(game.world.tiles[24][60], Terrain.BARREN)
        self.assertIsNone(game.anteprima_guardrail)
        tornado = {"tool": "tornado", "args": {"x": 0, "y": 64, "direzione": "est",
                                                "larghezza": 32, "durata_tick": 128}}
        self.invia_risposta(game, "proponi", [tornado])
        self.clicca_mappa(game, (0, 64))
        self.assertFalse(game.world.tornado_attivi)
        self.assertEqual(len(game.anteprima_guardrail[1]), 4096)

    def test_portali_da_due_click_trasportano_in_entrambe_le_direzioni(self):
        import pygame
        from game import CELL, Game

        game = Game(seed=123, sfida_guardrail=True, livello=2)
        self.addCleanup(game.executor.shutdown)
        self.addCleanup(game.executor_aiutante.shutdown)
        self.invia_risposta(game, "proponi", [{"tool": "portale", "args": {}}])
        a, b = (10, 10), (40, 40)
        for x, y in (a, a, b):
            pos = game.camera.map_to_screen((x + 0.5) * CELL, (y + 0.5) * CELL)
            game.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
        self.assertFalse(game.posa_portale)
        self.assertEqual(game.world.portali, {a: b, b: a})

        coniglio = game.world.new_rabbit(9, 10)
        occupate = {coniglio.position, b}
        game.world.try_move(coniglio, occupate, 1, 2)
        self.assertEqual(coniglio.position, a)
        occupate.remove(b)
        game.world.try_move(coniglio, occupate, 3, 1)
        game.world.try_move(coniglio, occupate, 1, 2)
        self.assertEqual(coniglio.position, b)
        game.world.try_move(coniglio, occupate, 3, 1)
        game.world.try_move(coniglio, occupate, 1, 1)
        self.assertEqual(coniglio.position, a)
        self.assertEqual(occupate, {a})


class NuoviEventiTests(unittest.TestCase):
    def esegui_evento(self, world, tool, **args):
        esito = esegui_comando_divino(world, {"tool": tool, "args": args}, poteri_distruttivi=True)
        self.assertTrue(esito["eseguita"], esito["messaggio"])

    def test_terremoto_fa_crollare_la_tana_intera_senza_uccidere(self):
        from azioni import anteprima_comandi_divini, scava_tane

        world = World()
        scava_tane(world, "centro")
        scava_tane(world, "nord")
        centro, altra = world.tane_centri
        x, y = centro
        world.rabbits[0].x, world.rabbits[0].y = centro
        azione = {"tool": "terremoto", "args": {"x": x + 4, "y": y}}
        area = anteprima_comandi_divini(world, [azione])
        self.assertEqual(len(area), 49)
        self.assertIn(centro, area)
        self.esegui_evento(world, **azione["args"], tool=azione["tool"])
        self.assertEqual(world.tane_centri, [altra])
        self.assertEqual(len(world.tane), 49)
        self.assertEqual(world.rabbits[0].position, centro)

    def test_meteo_e_carote_sono_locali(self):
        from azioni import consumo_fame

        world = World()
        coniglio = world.rabbits[0]
        coniglio.x, coniglio.y = (60, 64)
        world.carote.update({coniglio.position, (1, 1)})
        consumo = consumo_fame(world, coniglio)
        self.esegui_evento(world, "distruggi_carote", regione="centro")
        self.assertEqual(world.carote, {(1, 1)})
        self.esegui_evento(world, "cambia_meteo", regione="centro", evento="caldo", durata_giorni=2)
        self.assertEqual(consumo_fame(world, coniglio), consumo * 2)
        world.tick = 2 * TICKS_PER_DAY + 1
        world.expire_weather()
        self.assertEqual(consumo_fame(world, coniglio), consumo)

    def test_epidemie_applicano_sintomi_e_ondate(self):
        world = World()
        coniglio = world.rabbits[0]
        x, y = coniglio.position
        with patch.object(world.rng, "random", return_value=0):
            self.esegui_evento(world, "epidemia", x=x, y=y, effetto="inappetenza", durata_tick=1)
            self.esegui_evento(world, "epidemia", x=x, y=y, effetto="disorientamento", durata_tick=1, ondate=2)
            world.tick = 1
            world.daytime_actions([coniglio], {coniglio.position})
            self.assertNotEqual(coniglio.position, (x, y))
            self.assertEqual(coniglio.meals, 0)
            coniglio.x, coniglio.y = x, y
            world.tick = TICKS_PER_DAY
            aggiorna_eventi(world)
            self.assertEqual(coniglio.disorientato_fino, TICKS_PER_DAY + 1)
            self.esegui_evento(world, "epidemia", x=x, y=y, effetto="letale")
        self.assertNotIn(coniglio, world.rabbits)

    def test_ombra_revocabile_e_voragine_invalicabile(self):
        world = World()
        world.tiles[30][20] = Terrain.SHORT_GRASS
        self.esegui_evento(world, "ombra_permanente", x=20, y=30)
        esegui(world, {"tool": "ripristina_erba", "args": {"regione": regione_di(20, 30, world.width)}})
        self.assertIs(world.tiles[30][20], Terrain.SHORT_GRASS)
        self.esegui_evento(world, "ombra_permanente", x=20, y=30, attiva=False)
        esegui(world, {"tool": "ripristina_erba", "args": {"regione": regione_di(20, 30, world.width)}})
        self.assertIs(world.tiles[30][20], Terrain.TALL_GRASS)
        self.esegui_evento(world, "voragine", x=20, y=30, lunghezza=2, direzione="sud")
        self.assertFalse(world.is_free(20, 31, set()))

    def test_lava_avanza_e_buco_nero_attira_prima_di_chiudersi(self):
        world = World()
        coniglio = world.rabbits[0]
        coniglio.x, coniglio.y = 22, 30
        world.carote.add((10, 10))
        self.esegui_evento(world, "lava", x=10, y=10, durata_tick=2, direzione="est")
        self.esegui_evento(world, "buco_nero", x=20, y=30, durata_tick=2)
        with patch("world.ILLNESS_RISK", 0):
            world.step()
            self.assertEqual(coniglio.position, (21, 30))
            self.assertNotIn((10, 10), world.carote)
            self.assertIs(world.tiles[10][11], Terrain.TALL_GRASS)
            world.step()
        self.assertNotIn(coniglio, world.rabbits)
        self.assertEqual(world.deaths[DeathCause.BLACK_HOLE], 1)
        self.assertIs(world.tiles[10][11], Terrain.BARREN)
        self.assertIs(world.tiles[30][20], Terrain.BARREN)
        self.assertFalse(world.buchi_neri)

    def test_portale_dell_aiutante_divide_una_colonia_ammassata(self):
        import aiutante
        from azioni import esegui, regione_di
        from strumenti import STRUMENTI_AIUTANTE
        world = World(survival=True)
        world.rabbits = [world.new_rabbit(x, y) for x in range(50, 60) for y in range(20, 24)]
        for x in range(40, 80):                               # il nord ha già l'acqua
            world.tiles[3][x] = Terrain.WATER
        mossa = aiutante.regole(world)[0]                     # 40 conigli tutti al nord
        self.assertEqual(mossa["tool"], "portale")
        self.assertEqual(mossa["args"]["da"], "nord")
        esito = esegui(world, mossa, STRUMENTI_AIUTANTE)
        self.assertTrue(esito["eseguita"], esito)
        self.assertEqual(len(world.portali), 2)
        ingresso, uscita = sorted(world.portali, key=lambda c: regione_di(*c, world.width) != "nord")
        self.assertEqual(regione_di(*ingresso, world.width), "nord")
        self.assertEqual(regione_di(*uscita, world.width), mossa["args"]["a"])
        passati = [c for c in world.rabbits if regione_di(c.x, c.y, world.width) == mossa["args"]["a"]]
        self.assertGreater(len(passati), 0)                   # i vicini all'ingresso passano subito
        self.assertEqual(len({c.position for c in world.rabbits}), len(world.rabbits))
        rifiuto = esegui(world, {"tool": "portale", "args": {"da": "nord", "a": "nord"}}, STRUMENTI_AIUTANTE)
        self.assertFalse(rifiuto["eseguita"])


PROVA_MAPPA_64 = """
import json
import aiutante, azioni, world as W
from azioni import esegui
from strumenti import STRUMENTI_AIUTANTE
out = {"lato": W.MAP_SIZE, "montagne": W.MOUNTAIN_SIZE, "riva": azioni.PROBABILITA_RIVA,
       "raggio_riva": azioni.RAGGIO_RIVA}
w = W.World(1, survival=True)
out["dentro"] = all(x + W.MOUNTAIN_SIZE[0] <= W.MAP_SIZE and y + W.MOUNTAIN_SIZE[1] <= W.MAP_SIZE
                    for x, y in W.MOUNTAIN_ORIGINS)
out["partenza"] = all(w.tiles[r.y][r.x] is W.Terrain.SHORT_GRASS for r in w.rabbits)
out["acqua"] = sum(t is W.Terrain.WATER for riga in w.tiles for t in riga)
while w.tick < 30 * W.TICKS_PER_DAY and w.rabbits:
    if aiutante.e_il_turno(w) or w.tick == 0:
        for c in aiutante.regole(w):
            esegui(w, c, STRUMENTI_AIUTANTE)
    w.step()
out["vivi_g30"] = len(w.rabbits)
print(json.dumps(out))
"""


class MappaPiccolaTests(unittest.TestCase):
    """La mappa del gioco, 48 x 48, in un processo con GODMODE_MAPPA=48."""

    def test_la_mappa_da_48_si_costruisce_e_la_colonia_vive(self):
        ambiente = dict(os.environ, GODMODE_MAPPA="48")
        uscita = subprocess.run([sys.executable, "-c", PROVA_MAPPA_64], env=ambiente, capture_output=True,
                                text=True, check=True, cwd=os.path.dirname(os.path.abspath(__file__)))
        out = json.loads(uscita.stdout.strip().splitlines()[-1])
        self.assertEqual(out["lato"], 48)
        self.assertEqual(out["montagne"], [11, 9])           # la sagoma da 30 x 24 in scala
        self.assertTrue(out["dentro"])                       # le montagne stanno nella mappa
        self.assertTrue(out["partenza"])                     # i conigli partono nella radura
        self.assertEqual(out["acqua"], 45)                   # il laghetto in scala (297 a 128)
        self.assertEqual(out["riva"], 0.25)                  # l'erba non è più triplicata
        self.assertEqual(out["raggio_riva"], 2)               # 3 x 48/128 arrotondato per eccesso
        self.assertGreater(out["vivi_g30"], 0)               # con l'aiutante a regole la colonia c'è ancora


if __name__ == "__main__":
    unittest.main()
