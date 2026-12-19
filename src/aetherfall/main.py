"""Aetherfall game loop (pygame-ce front end over the headless core)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pygame

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.fov import compute_fov
from aetherfall.core.items import Item, item_from_template, use_item
from aetherfall.core.map_gen import FLOOR, generate_dungeon, is_walkable
from aetherfall.core.pathfinding import astar
from aetherfall.sound import SoundBank

GRID_WIDTH = 44
GRID_HEIGHT = 28
TILE_SIZE = 24
HUD_HEIGHT = 96

COLOR_BACKGROUND = (12, 12, 20)
COLOR_FLOOR = (38, 38, 52)
COLOR_WALL = (70, 66, 92)
COLOR_PLAYER = (240, 220, 120)
COLOR_TEXT = (230, 230, 235)
COLOR_HUD = (20, 20, 30)
COLOR_UNSEEN = (5, 5, 8)
COLOR_STAIRS = (255, 255, 255)

VIEW_RADIUS = 8
# Enemies only hunt the hero once they are reasonably close; otherwise the
# whole floor would converge on the entrance before it is even explored.
ENEMY_AGGRO_RANGE = 12

MOVE_KEYS = {
    pygame.K_UP: (0, -1),
    pygame.K_w: (0, -1),
    pygame.K_DOWN: (0, 1),
    pygame.K_s: (0, 1),
    pygame.K_LEFT: (-1, 0),
    pygame.K_a: (-1, 0),
    pygame.K_RIGHT: (1, 0),
    pygame.K_d: (1, 0),
}
DESCEND_KEYS = (pygame.K_GREATER, pygame.K_PERIOD, pygame.K_RETURN, pygame.K_KP_ENTER)


def _load_data(filename: str) -> dict | None:
    data_path = Path(__file__).resolve().parents[2] / "data" / filename
    if data_path.is_file():
        return json.loads(data_path.read_text(encoding="utf-8"))
    return None


def load_enemy_templates() -> dict:
    """Load enemy definitions from data/enemies.json.

    Falls back to a single built-in template when the data file is not
    present (for example, when running from an installed wheel).
    """
    templates = _load_data("enemies.json")
    if templates is not None:
        return templates
    return {
        "goblin_skirmisher": {
            "name": "Goblin Skirmisher",
            "hp": 10,
            "attack": 4,
            "defense": 0,
            "speed": 12,
            "tier": 1,
            "color": [80, 200, 80],
        }
    }


def load_item_templates() -> dict:
    """Load item definitions from data/items.json (with a fallback)."""
    templates = _load_data("items.json")
    if templates is not None:
        return templates
    return {
        "health_potion": {
            "name": "Health Potion",
            "kind": "potion",
            "heal": 15,
            "color": [220, 80, 80],
        }
    }


class Game:
    """One run: descend level by level until the hero falls."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.level = 1
        self.player = Fighter(
            name="Hero",
            hp=40,
            max_hp=40,
            attack=8,
            defense=2,
            speed=10,
            color=COLOR_PLAYER,
        )
        self.inventory: dict[str, int] = {"health_potion": 1}
        self.log: list[str] = ["You descend into Aetherfall."]
        self.grid: list[list[int]] = []
        self.rooms = []
        self.enemies: list[Fighter] = []
        self.items: list[Item] = []
        self.stairs: tuple[int, int] = (0, 0)
        self.visible: set[tuple[int, int]] = set()
        self.explored: set[tuple[int, int]] = set()
        self._floor_cleared_announced = False
        self.sounds: SoundBank | None = None
        self._generate_level()

    def _play(self, name: str) -> None:
        if self.sounds is not None:
            self.sounds.play(name)

    # -- level setup -----------------------------------------------------

    def _level_seed(self) -> int:
        return self.seed + (self.level - 1) * 7919

    def _generate_level(self) -> None:
        self.grid, self.rooms = generate_dungeon(
            width=GRID_WIDTH, height=GRID_HEIGHT, seed=self._level_seed()
        )
        self.player.position = self.rooms[0].center
        # Stairs sit in the last room, offset from its center so they do
        # not share a tile with the enemy spawned there.
        last = self.rooms[-1]
        self.stairs = (last.x + 1, last.y + 1)
        self.enemies = self._spawn_enemies()
        self.items = self._spawn_items()
        self.explored = set()
        self._floor_cleared_announced = False
        self._update_fov()

    def descend(self) -> None:
        """Go down the stairs to the next, harder level."""
        if not self.player.is_alive:
            return
        if self.player.position != self.stairs:
            self.log.append("There are no stairs here. Find the '>' to descend.")
            return
        self.level += 1
        healed = min(5, self.player.max_hp - self.player.hp)
        self.player.hp += healed
        self._generate_level()
        message = f"You descend to level {self.level}. The dark deepens."
        if healed:
            message += f" (+{healed} HP)"
        self.log.append(message)
        self._play("descend")

    def _spawn_enemies(self) -> list[Fighter]:
        templates = load_enemy_templates()
        rng = random.Random(self._level_seed() + 1)
        enemies: list[Fighter] = []
        # Enemies live in the later rooms, away from the player's start.
        # Rooms further from the entrance (and deeper dungeon levels) draw
        # from higher enemy tiers, so the danger ramps up as you explore.
        # Deeper levels also scale enemy stats and add extra spawns.
        hp_bonus = (self.level - 1) * 3
        attack_bonus = (self.level - 1) // 2
        spawn_rooms = self.rooms[1:]
        for index, room in enumerate(spawn_rooms):
            depth = index / max(1, len(spawn_rooms) - 1)
            max_tier = 1 + round(depth * 2) + (self.level - 1)
            pool = [
                key
                for key in sorted(templates)
                if templates[key].get("tier", 1) <= max_tier
            ]
            count = 2 if self.level >= 3 and index % 2 == 0 else 1
            for slot in range(count):
                template = templates[rng.choice(pool)]
                position = room.center if slot == 0 else (room.x + 1, room.y + 1)
                if position == self.stairs:
                    position = (room.x + room.width - 2, room.y + 1)
                hp = template["hp"] + hp_bonus
                enemies.append(
                    Fighter(
                        name=template["name"],
                        hp=hp,
                        max_hp=hp,
                        attack=template["attack"] + attack_bonus,
                        defense=template["defense"],
                        speed=template["speed"],
                        position=position,
                        color=tuple(template["color"]),
                    )
                )
        return enemies

    def _spawn_items(self) -> list[Item]:
        templates = load_item_templates()
        rng = random.Random(self._level_seed() + 2)
        items: list[Item] = []
        # A few potions scattered in rooms away from the entrance; deeper
        # levels can hold the stronger brews.
        pool = ["health_potion"]
        if self.level >= 2 and "greater_health_potion" in templates:
            pool.append("greater_health_potion")
        if self.level >= 4 and "elixir_of_vigor" in templates:
            pool.append("elixir_of_vigor")
        rooms = self.rooms[1:]
        rng.shuffle(rooms)
        for room in rooms[:3]:
            key = rng.choice(pool)
            if key in templates:
                items.append(item_from_template(key, templates[key], room.center))
        return items

    # -- player actions --------------------------------------------------

    def potion_count(self) -> int:
        return sum(self.inventory.values())

    def use_potion(self) -> None:
        """Drink the weakest carried potion; costs a turn."""
        if not self.player.is_alive:
            return
        templates = load_item_templates()
        carried = [key for key, count in self.inventory.items() if count > 0]
        if not carried:
            self.log.append("You have no potions left.")
            return
        key = min(carried, key=lambda k: templates.get(k, {}).get("heal", 0))
        self.inventory[key] -= 1
        item = item_from_template(key, templates[key], self.player.position)
        self.log.append(use_item(self.player, item))
        self._play("potion")
        self._enemy_turns()

    def enemy_at(self, position: tuple[int, int]) -> Fighter | None:
        for enemy in self.enemies:
            if enemy.is_alive and enemy.position == position:
                return enemy
        return None

    def player_move(self, dx: int, dy: int) -> None:
        """Move the hero one tile, or bump-attack an enemy in the way."""
        if not self.player.is_alive:
            return
        target = (self.player.position[0] + dx, self.player.position[1] + dy)
        enemy = self.enemy_at(target)
        if enemy is not None:
            self.log.append(resolve_attack(self.player, enemy))
            self._play("enemy_death" if not enemy.is_alive else "hit")
        elif is_walkable(self.grid, target[0], target[1]):
            self.player.position = target
            if target == self.stairs:
                self.log.append("Stairs lead down. Press > to descend.")
        else:
            return  # Bumped into a wall: no turn is spent.
        self._pick_up_items()
        self._update_fov()
        self._enemy_turns()

    def _pick_up_items(self) -> None:
        remaining = []
        for item in self.items:
            if item.position == self.player.position:
                self.inventory[item.key] = self.inventory.get(item.key, 0) + 1
                self.log.append(f"You pick up a {item.name}.")
                self._play("pickup")
            else:
                remaining.append(item)
        self.items = remaining

    def _update_fov(self) -> None:
        self.visible = compute_fov(self.grid, self.player.position, VIEW_RADIUS)
        self.explored |= self.visible

    def _enemy_turns(self) -> None:
        for enemy in self.enemies:
            if not enemy.is_alive or not self.player.is_alive:
                continue
            distance = abs(enemy.position[0] - self.player.position[0]) + abs(
                enemy.position[1] - self.player.position[1]
            )
            if distance > ENEMY_AGGRO_RANGE:
                continue
            path = astar(self.grid, enemy.position, self.player.position)
            if len(path) > 2:
                step = path[1]
                if self.enemy_at(step) is None:
                    enemy.position = step
            elif len(path) == 2:
                self.log.append(resolve_attack(enemy, self.player))
                self._play("player_hurt")
        if not self.player.is_alive:
            self.log.append(
                f"You have fallen on level {self.level}. Press R to try again."
            )
        elif (
            self.enemies
            and all(not e.is_alive for e in self.enemies)
            and not self._floor_cleared_announced
        ):
            self._floor_cleared_announced = True
            self.log.append("Floor cleared! Find the stairs (>) and descend.")


def draw(screen: pygame.Surface, game: Game, font: pygame.font.Font) -> None:
    screen.fill(COLOR_BACKGROUND)
    for y, row in enumerate(game.grid):
        for x, tile in enumerate(row):
            if (x, y) in game.visible:
                color = COLOR_FLOOR if tile == FLOOR else COLOR_WALL
            elif (x, y) in game.explored:
                base = COLOR_FLOOR if tile == FLOOR else COLOR_WALL
                color = tuple(channel // 3 for channel in base)
            else:
                color = COLOR_UNSEEN
            rect = (x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE - 1, TILE_SIZE - 1)
            pygame.draw.rect(screen, color, rect)
    if game.stairs in game.explored:
        glyph = font.render(">", True, COLOR_STAIRS)
        screen.blit(
            glyph,
            (game.stairs[0] * TILE_SIZE + 7, game.stairs[1] * TILE_SIZE + 3),
        )
    for item in game.items:
        if item.position in game.visible:
            rect = (
                item.position[0] * TILE_SIZE + TILE_SIZE // 4,
                item.position[1] * TILE_SIZE + TILE_SIZE // 4,
                TILE_SIZE // 2,
                TILE_SIZE // 2,
            )
            pygame.draw.rect(screen, item.color, rect)
    for enemy in game.enemies:
        if enemy.is_alive and enemy.position in game.visible:
            _draw_fighter(screen, enemy)
    if game.player.is_alive:
        _draw_fighter(screen, game.player)

    hud_top = GRID_HEIGHT * TILE_SIZE
    pygame.draw.rect(
        screen, COLOR_HUD, (0, hud_top, GRID_WIDTH * TILE_SIZE, HUD_HEIGHT)
    )
    status = (
        f"Level {game.level}   Hero HP {game.player.hp}/{game.player.max_hp}   "
        f"Enemies left: {sum(e.is_alive for e in game.enemies)}   "
        f"Potions: {game.potion_count()} (Q drink)   "
        "Arrows/WASD move, bump to attack, > descend, R restart"
    )
    screen.blit(font.render(status, True, COLOR_TEXT), (8, hud_top + 6))
    for index, message in enumerate(game.log[-3:]):
        screen.blit(
            font.render(message, True, COLOR_TEXT), (8, hud_top + 30 + index * 20)
        )
    pygame.display.flip()


def _draw_fighter(screen: pygame.Surface, fighter: Fighter) -> None:
    center = (
        fighter.position[0] * TILE_SIZE + TILE_SIZE // 2,
        fighter.position[1] * TILE_SIZE + TILE_SIZE // 2,
    )
    pygame.draw.circle(screen, fighter.color, center, TILE_SIZE // 2 - 2)


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode(
        (GRID_WIDTH * TILE_SIZE, GRID_HEIGHT * TILE_SIZE + HUD_HEIGHT)
    )
    pygame.display.set_caption("Aetherfall")
    font = pygame.font.SysFont(None, 20)
    clock = pygame.time.Clock()
    sounds = SoundBank()
    game = Game(seed=42)
    game.sounds = sounds

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_q, pygame.K_h):
                    game.use_potion()
                elif event.key in DESCEND_KEYS:
                    game.descend()
                elif event.key == pygame.K_r:
                    game = Game(seed=random.randint(0, 10**9))
                    game.sounds = sounds
                elif event.key in MOVE_KEYS:
                    dx, dy = MOVE_KEYS[event.key]
                    game.player_move(dx, dy)
        draw(screen, game, font)
        clock.tick(30)

    pygame.quit()


if __name__ == "__main__":
    main()
