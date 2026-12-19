"""Aetherfall game loop (pygame-ce front end over the headless core)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pygame

from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.map_gen import FLOOR, generate_dungeon, is_walkable
from aetherfall.core.pathfinding import astar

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


def load_enemy_templates() -> dict:
    """Load enemy definitions from data/enemies.json.

    Falls back to a single built-in template when the data file is not
    present (for example, when running from an installed wheel).
    """
    data_path = Path(__file__).resolve().parents[2] / "data" / "enemies.json"
    if data_path.is_file():
        return json.loads(data_path.read_text(encoding="utf-8"))
    return {
        "goblin_skirmisher": {
            "name": "Goblin Skirmisher",
            "hp": 10,
            "attack": 4,
            "defense": 0,
            "speed": 12,
            "color": [80, 200, 80],
        }
    }


class Game:
    """One run: a generated dungeon, the hero, and its enemies."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.grid, self.rooms = generate_dungeon(
            width=GRID_WIDTH, height=GRID_HEIGHT, seed=seed
        )
        start = self.rooms[0].center
        self.player = Fighter(
            name="Hero",
            hp=40,
            max_hp=40,
            attack=8,
            defense=2,
            speed=10,
            position=start,
            color=COLOR_PLAYER,
        )
        self.enemies = self._spawn_enemies()
        self.log: list[str] = ["You descend into Aetherfall."]

    def _spawn_enemies(self) -> list[Fighter]:
        templates = load_enemy_templates()
        rng = random.Random(self.seed + 1)
        enemies: list[Fighter] = []
        # Enemies live in the later rooms, away from the player's start.
        for room in self.rooms[1:]:
            template = templates[rng.choice(sorted(templates))]
            enemies.append(
                Fighter(
                    name=template["name"],
                    hp=template["hp"],
                    max_hp=template["hp"],
                    attack=template["attack"],
                    defense=template["defense"],
                    speed=template["speed"],
                    position=room.center,
                    color=tuple(template["color"]),
                )
            )
        return enemies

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
        elif is_walkable(self.grid, target[0], target[1]):
            self.player.position = target
        else:
            return  # Bumped into a wall: no turn is spent.
        self._enemy_turns()

    def _enemy_turns(self) -> None:
        for enemy in self.enemies:
            if not enemy.is_alive or not self.player.is_alive:
                continue
            path = astar(self.grid, enemy.position, self.player.position)
            if len(path) > 2:
                step = path[1]
                if self.enemy_at(step) is None:
                    enemy.position = step
            elif len(path) == 2:
                self.log.append(resolve_attack(enemy, self.player))
        if not self.player.is_alive:
            self.log.append("You have fallen. Press R to try again.")
        elif self.enemies and all(not e.is_alive for e in self.enemies):
            self.log.append("The dungeon is clear. Press R for a new one.")


def draw(screen: pygame.Surface, game: Game, font: pygame.font.Font) -> None:
    screen.fill(COLOR_BACKGROUND)
    for y, row in enumerate(game.grid):
        for x, tile in enumerate(row):
            color = COLOR_FLOOR if tile == FLOOR else COLOR_WALL
            rect = (x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE - 1, TILE_SIZE - 1)
            pygame.draw.rect(screen, color, rect)
    for enemy in game.enemies:
        if enemy.is_alive:
            _draw_fighter(screen, enemy)
    if game.player.is_alive:
        _draw_fighter(screen, game.player)

    hud_top = GRID_HEIGHT * TILE_SIZE
    pygame.draw.rect(
        screen, COLOR_HUD, (0, hud_top, GRID_WIDTH * TILE_SIZE, HUD_HEIGHT)
    )
    status = (
        f"Hero HP {game.player.hp}/{game.player.max_hp}   "
        f"Enemies left: {sum(e.is_alive for e in game.enemies)}   "
        "Arrows/WASD move, bump to attack, R restart"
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
    game = Game(seed=42)

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    game = Game(seed=random.randint(0, 10**9))
                elif event.key in MOVE_KEYS:
                    dx, dy = MOVE_KEYS[event.key]
                    game.player_move(dx, dy)
        draw(screen, game, font)
        clock.tick(30)

    pygame.quit()


if __name__ == "__main__":
    main()
