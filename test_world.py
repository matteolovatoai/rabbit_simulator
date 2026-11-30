import unittest
from itertools import combinations
from unittest.mock import patch

from world import DeathCause, Terrain, World, calendar_time


class WorldTests(unittest.TestCase):
    def test_initial_configuration(self):
        world = World()
        self.assertEqual((world.width, world.height, len(world.rabbits)), (128, 128, 5))
        self.assertTrue(all(tile is Terrain.TALL_GRASS for row in world.tiles for tile in row))
        for rabbit in world.rabbits:
            self.assertEqual((rabbit.born_at, rabbit.food, rabbit.meals, rabbit.last_birth),
                             (0, 100, 0, None))
        for first, second in combinations(world.rabbits, 2):
            self.assertGreaterEqual(abs(first.x - second.x) + abs(first.y - second.y), 10)

    def test_calendar_and_exact_old_age_at_each_birth_phase(self):
        self.assertEqual([calendar_time(t) for t in range(8)],
                         [(1, tick) for tick in range(8)])
        for born_at in range(8, 16):
            with self.subTest(born_at=born_at):
                world = World()
                world.tick = born_at
                self.assertEqual(world.daylight, born_at % 8 < 5)
                rabbit = world.new_rabbit(3, 3)
                world.rabbits = [rabbit]
                for age in range(1, 56):
                    rabbit.food = 100
                    rabbit.meals = 0
                    world.step()
                    self.assertIn(rabbit, world.rabbits)
                    self.assertEqual(rabbit.life_day(world.tick), age // 8 + 1)
                self.assertEqual(rabbit.age(world.tick), 55)
                with patch.object(world, "daytime_actions", wraps=world.daytime_actions) as actions:
                    world.step()
                    if world.daylight:
                        self.assertEqual(actions.call_args.args[0], [])
                self.assertTrue(world.finished)
                self.assertEqual(world.deaths[DeathCause.OLD_AGE], 1)
                birth_day, birth_tick = calendar_time(born_at)
                self.assertEqual(calendar_time(world.tick), (birth_day + 7, birth_tick))
                world.step()
                self.assertEqual(world.tick, born_at + 56)

    def test_one_retry_uses_space_freed_by_first_scan(self):
        world, rabbits = self.corridor(2)
        with patch.object(world.rng, "shuffle"), patch.object(world.rng, "randrange", return_value=1):
            world.step()
        self.assertEqual([rabbit.position for rabbit in rabbits], [(2, 1), (3, 1)])
        self.assertEqual([rabbit.food for rabbit in rabbits], [90, 90])

    def test_no_third_scan_when_space_opens_in_second(self):
        world, rabbits = self.corridor(3)
        with patch.object(world.rng, "shuffle"), patch.object(world.rng, "randrange", return_value=1):
            world.step()
        self.assertEqual([rabbit.position for rabbit in rabbits], [(1, 1), (3, 1), (4, 1)])
        self.assertEqual([rabbit.food for rabbit in rabbits], [90, 90, 90])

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
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (30, 1, 1))
        self.assertIs(world.tiles[1][1], Terrain.SHORT_GRASS)
        world.tiles[1][1] = Terrain.TALL_GRASS
        world.step()
        self.assertEqual((rabbit.food, rabbit.meals, rabbit.last_meal), (20, 1, 1))
        world.tick = 4
        position = rabbit.position
        world.step()
        self.assertEqual((rabbit.position, rabbit.food, rabbit.last_meal), (position, 10, 1))
        self.assertIs(world.tiles[rabbit.y][rabbit.x], Terrain.TALL_GRASS)

    def test_full_food_decides_before_the_ten_point_cost(self):
        for roll, expected_meals in [(0.25, 1), (0.75, 0)]:
            world = World()
            rabbit = world.new_rabbit(2, 2)
            world.rabbits = [rabbit]
            with patch.object(world.rng, "random", return_value=roll):
                world.step()
            self.assertEqual((rabbit.food, rabbit.meals), (90, expected_meals))

    def test_night_birth_and_cost_can_kill_only_parent(self):
        world, parent = self.night_parent()
        parent.food = 55
        world.step()
        self.assertEqual((world.tick, world.births, world.deaths[DeathCause.HUNGER]),
                         (21, 1, 1))
        child, = world.rabbits
        self.assertEqual((child.born_at, child.food, child.meals, child.last_birth),
                         (21, 100, 0, None))
        self.assertEqual(abs(child.x - parent.x) + abs(child.y - parent.y), 1)
        self.assertEqual((parent.meals, parent.last_birth, parent.food), (0, 21, 0))
        world.step()
        self.assertEqual((child.age(world.tick), child.food), (1, 90))

    def test_cooldown_ends_at_exactly_sixteen_ticks(self):
        world, parent = self.night_parent()
        parent.last_birth = 6
        world.step()
        self.assertEqual((world.births, parent.meals, parent.last_birth), (0, 2, 6))
        world.step()
        self.assertEqual((world.births, parent.meals, parent.last_birth, parent.food),
                         (1, 0, 22, 30))

    def test_birth_without_space_is_deferred_and_age_checked_again(self):
        world, parent = self.night_parent()
        parent.born_at = -18  # Al tick 21 avrà 39 tick di vita.
        for x, y in [(2, 3), (3, 2), (4, 3), (3, 4)]:
            world.set_water(x, y)
        world.step()
        self.assertEqual((world.births, parent.food, parent.meals, parent.last_birth),
                         (0, 90, 2, None))
        world.tiles[3][4] = Terrain.SHORT_GRASS
        world.step()
        self.assertEqual((world.births, parent.food, parent.life_day(world.tick)), (0, 80, 6))

    def test_dawn_regrowth_and_drowning(self):
        world = World()
        world.tick = 7
        rabbit = world.new_rabbit(20, 20)
        rabbit.last_meal = 7
        world.rabbits = [rabbit]
        for x in range(20):
            world.tiles[0][x] = Terrain.SHORT_GRASS
        world.set_water(20, 0)
        world.step()
        self.assertEqual(world.tiles[0].count(Terrain.SHORT_GRASS), 5)
        self.assertIs(world.tiles[0][20], Terrain.WATER)
        world.set_water(*rabbit.position)
        self.assertTrue(world.finished)
        self.assertEqual(world.deaths[DeathCause.DROWNING], 1)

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
    def night_parent():
        world = World()
        world.tick = 5
        parent = world.new_rabbit(3, 3)
        parent.meals = 2
        world.rabbits = [parent]
        world.tick = 20
        return world, parent


if __name__ == "__main__":
    unittest.main()
