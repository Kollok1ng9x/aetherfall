"""Aetherfall game loop (pygame-ce front end over the headless core)."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

import pygame

from aetherfall import __version__
from aetherfall.core.combat import Fighter, resolve_attack
from aetherfall.core.fov import compute_fov
from aetherfall.core.items import Item, item_from_template, use_item
from aetherfall.core.map_gen import FLOOR, generate_dungeon, is_walkable
from aetherfall.core.pathfinding import astar
from aetherfall.core.ranged import can_ranged_attack, distance
from aetherfall.core.savegame import (
    SAVE_FORMAT,
    SAVE_VERSION,
    SaveError,
    fighter_from_dict,
    fighter_to_dict,
    grid_from_rows,
    grid_to_rows,
    item_from_dict,
    item_to_dict,
    require_floor,
    require_in_bounds,
    rooms_from_data,
)
from aetherfall.core.status import (
    StatusEffect,
    get_status,
    status_from_template,
    tick_statuses,
)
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
COLOR_POISON = (110, 230, 110)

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


def default_save_path() -> Path:
    """Where F5/F9 save and load, overridable for tests and portable runs."""
    override = os.environ.get("AETHERFALL_SAVE_PATH")
    if override:
        return Path(override)
    return Path.home() / ".aetherfall" / "savegame.json"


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
            "cures_status": "poison",
            "color": [220, 80, 80],
        },
        "short_bow": {
            "name": "Short Bow",
            "kind": "weapon",
            "damage": 5,
            "range": 6,
            "status_on_hit": "poison",
            "color": [190, 140, 80],
        },
        "arrows": {
            "name": "Arrows",
            "kind": "ammo",
            "amount": 6,
            "color": [230, 210, 160],
        },
    }


def load_status_templates() -> dict:
    """Load status definitions from data/status_effects.json."""
    templates = _load_data("status_effects.json")
    if templates is not None:
        return templates
    return {"poison": {"name": "Poison", "damage_per_turn": 1, "duration": 3}}


def status_template(key: str | None) -> StatusEffect | None:
    """Resolve a status key from the data file to a fresh template."""
    if not key:
        return None
    template = load_status_templates().get(key)
    if template is None:
        return None
    return status_from_template(key, template)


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
        self.inventory: dict[str, int] = {
            "health_potion": 1,
            "short_bow": 1,
            "arrows": 12,
        }
        self.turn_count = 0
        self.log: list[str] = [
            "You descend into Aetherfall.",
            "Move with arrows/WASD. F shoots your bow; Q drinks a potion.",
            "Archers aim for a turn before firing — break their line of sight!",
        ]
        self.grid: list[list[int]] = []
        self.rooms = []
        self.enemies: list[Fighter] = []
        self.items: list[Item] = []
        self.stairs: tuple[int, int] = (0, 0)
        self.visible: set[tuple[int, int]] = set()
        self.explored: set[tuple[int, int]] = set()
        self._floor_cleared_announced = False
        self._death_announced = False
        self.sounds: SoundBank | None = None
        self._generate_level()

    # -- save / load -----------------------------------------------------

    def to_save_data(self) -> dict:
        """Serialize the whole run (see core/savegame.py for the format)."""
        return {
            "format": SAVE_FORMAT,
            "version": SAVE_VERSION,
            "game_version": __version__,
            "seed": self.seed,
            "level": self.level,
            "turn_count": self.turn_count,
            "grid": grid_to_rows(self.grid),
            "rooms": [
                {
                    "x": room.x,
                    "y": room.y,
                    "width": room.width,
                    "height": room.height,
                }
                for room in self.rooms
            ],
            "stairs": list(self.stairs),
            "player": fighter_to_dict(self.player),
            "enemies": [fighter_to_dict(enemy) for enemy in self.enemies],
            "items": [item_to_dict(item) for item in self.items],
            "inventory": dict(self.inventory),
            "explored": sorted(list(position) for position in self.explored),
            "log": list(self.log[-50:]),
            "floor_cleared_announced": self._floor_cleared_announced,
            "death_announced": self._death_announced,
        }

    @classmethod
    def from_save_data(cls, data: object) -> Game:
        """Rebuild a run from save data, validating every field.

        Raises SaveError with a readable reason for corrupt, incomplete,
        or wrong-version saves; the current game is never half-replaced
        because the caller only swaps games after this returns.
        """
        if not isinstance(data, dict):
            raise SaveError("Save file does not contain a saved game.")
        if data.get("format") != SAVE_FORMAT:
            raise SaveError("Save file is not an Aetherfall save.")
        if data.get("version") != SAVE_VERSION:
            raise SaveError(
                f"Save version {data.get('version')!r} is not supported "
                f"(expected {SAVE_VERSION})."
            )
        game = cls.__new__(cls)
        game.seed = data.get("seed")
        if not isinstance(game.seed, int) or isinstance(game.seed, bool):
            raise SaveError("Save field 'seed' must be an integer.")
        game.level = data.get("level")
        if (
            not isinstance(game.level, int)
            or isinstance(game.level, bool)
            or game.level < 1
        ):
            raise SaveError("Save field 'level' must be a positive integer.")
        game.turn_count = data.get("turn_count", 0)
        if (
            not isinstance(game.turn_count, int)
            or isinstance(game.turn_count, bool)
            or game.turn_count < 0
        ):
            raise SaveError("Save field 'turn_count' must be a non-negative integer.")
        game.grid = grid_from_rows(data.get("grid"))
        game.rooms = rooms_from_data(data.get("rooms"), game.grid)
        stairs = data.get("stairs")
        if not (
            isinstance(stairs, list)
            and len(stairs) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in stairs)
        ):
            raise SaveError("Save field 'stairs' must be an [x, y] pair.")
        game.stairs = (stairs[0], stairs[1])
        require_floor(game.grid, game.stairs, "stairs")
        game.player = fighter_from_dict(data.get("player"), "player")
        require_floor(game.grid, game.player.position, "player.position")
        enemies_data = data.get("enemies")
        if not isinstance(enemies_data, list):
            raise SaveError("Save field 'enemies' must be a list.")
        game.enemies = [
            fighter_from_dict(entry, f"enemies[{index}]")
            for index, entry in enumerate(enemies_data)
        ]
        occupied = {game.player.position}
        for index, enemy in enumerate(game.enemies):
            require_floor(game.grid, enemy.position, f"enemies[{index}].position")
            if enemy.is_alive:
                if enemy.position in occupied:
                    raise SaveError("Save has two living combatants on one tile.")
                occupied.add(enemy.position)
        items_data = data.get("items")
        if not isinstance(items_data, list):
            raise SaveError("Save field 'items' must be a list.")
        game.items = [
            item_from_dict(entry, f"items[{index}]")
            for index, entry in enumerate(items_data)
        ]
        for index, item in enumerate(game.items):
            require_floor(game.grid, item.position, f"items[{index}].position")
        inventory = data.get("inventory")
        if not isinstance(inventory, dict) or not all(
            isinstance(key, str)
            and isinstance(count, int)
            and not isinstance(count, bool)
            and count >= 0
            for key, count in inventory.items()
        ):
            raise SaveError("Save field 'inventory' must map items to counts.")
        game.inventory = dict(inventory)
        explored_data = data.get("explored", [])
        if not isinstance(explored_data, list):
            raise SaveError("Save field 'explored' must be a list.")
        game.explored = set()
        for index, entry in enumerate(explored_data):
            if not (
                isinstance(entry, list)
                and len(entry) == 2
                and all(
                    isinstance(v, int) and not isinstance(v, bool) and v >= 0
                    for v in entry
                )
            ):
                raise SaveError(f"Save field 'explored[{index}]' must be an [x, y] pair.")
            position = (entry[0], entry[1])
            require_in_bounds(game.grid, position, f"explored[{index}]")
            game.explored.add(position)
        log = data.get("log", [])
        if not isinstance(log, list) or not all(
            isinstance(message, str) for message in log
        ):
            raise SaveError("Save field 'log' must be a list of messages.")
        game.log = list(log) or ["You descend into Aetherfall."]
        for flag in ("floor_cleared_announced", "death_announced"):
            if not isinstance(data.get(flag, False), bool):
                raise SaveError(f"Save field '{flag}' must be true or false.")
        game._floor_cleared_announced = data.get("floor_cleared_announced", False)
        game._death_announced = data.get("death_announced", False)
        game.sounds = None
        game.visible = set()
        game._update_fov()  # also folds visible tiles into explored
        return game

    def save_to_file(self, path: Path | None = None) -> Path:
        """Write the save atomically (temp file, then replace)."""
        target = path if path is not None else default_save_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self.to_save_data(), indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(target)
        return target

    @classmethod
    def load_from_file(cls, path: Path | None = None) -> Game:
        target = path if path is not None else default_save_path()
        try:
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise SaveError("No saved game found. Press F5 to save first.") from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise SaveError(f"Save file is not valid JSON: {error.msg}.") from None
        return cls.from_save_data(data)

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
        # Descending takes a turn, so poison ticks before the hero leaves
        # this floor. Enemies on the new floor do not get a free turn.
        self.turn_count += 1
        self.log.extend(tick_statuses(self.player))
        if not self.player.is_alive:
            self._announce_death()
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

    def _free_tile(self, room, occupied: set[tuple[int, int]]):
        """First unoccupied floor tile in ``room``, preferring its center."""
        candidates = [room.center]
        candidates.extend(
            (x, y)
            for y in range(room.y, room.y + room.height)
            for x in range(room.x, room.x + room.width)
        )
        for position in candidates:
            if position not in occupied and is_walkable(
                self.grid, position[0], position[1]
            ):
                return position
        return None

    def _spawn_enemies(self) -> list[Fighter]:
        templates = load_enemy_templates()
        rng = random.Random(self._level_seed() + 1)
        enemies: list[Fighter] = []
        occupied = {self.player.position, self.stairs}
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
            for _slot in range(count):
                position = self._free_tile(room, occupied)
                if position is None:
                    continue
                occupied.add(position)
                key = rng.choice(pool)
                template = templates[key]
                hp = template["hp"] + hp_bonus
                ranged_attack = template.get("ranged_attack")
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
                        key=key,
                        ranged_range=template.get("ranged_range", 0),
                        ranged_attack=(
                            None
                            if ranged_attack is None
                            else ranged_attack + attack_bonus
                        ),
                        inflicts_status=status_template(
                            template.get("status_on_hit")
                        ),
                    )
                )
        return enemies

    def _spawn_items(self) -> list[Item]:
        templates = load_item_templates()
        rng = random.Random(self._level_seed() + 2)
        items: list[Item] = []
        occupied = {self.player.position, self.stairs}
        occupied.update(enemy.position for enemy in self.enemies)
        # Potions scattered in rooms away from the entrance; deeper levels
        # can hold stronger brews. Arrow bundles keep the bow usable.
        pool = ["health_potion"]
        if self.level >= 2 and "greater_health_potion" in templates:
            pool.append("greater_health_potion")
        if self.level >= 4 and "elixir_of_vigor" in templates:
            pool.append("elixir_of_vigor")
        rooms = list(self.rooms[1:])  # copy: never shuffle the real rooms
        rng.shuffle(rooms)
        plan = [rng.choice(pool) for _ in range(min(3, len(rooms)))]
        if "arrows" in templates:
            plan.extend(["arrows"] * min(2, max(0, len(rooms) - len(plan))))
        for room, key in zip(rooms, plan):
            if key not in templates:
                continue
            position = self._free_tile(room, occupied)
            if position is None:
                continue
            occupied.add(position)
            items.append(item_from_template(key, templates[key], position))
        return items

    # -- player actions --------------------------------------------------

    def potion_count(self) -> int:
        templates = load_item_templates()
        return sum(
            count
            for key, count in self.inventory.items()
            if templates.get(key, {}).get("kind") == "potion"
        )

    def arrow_count(self) -> int:
        return self.inventory.get("arrows", 0)

    def bow(self) -> Item | None:
        """The carried ranged weapon, if any (the hero starts with one)."""
        templates = load_item_templates()
        for key, count in self.inventory.items():
            template = templates.get(key, {})
            if count > 0 and template.get("kind") == "weapon":
                return item_from_template(key, template, self.player.position)
        return None

    def use_potion(self) -> None:
        """Drink the weakest carried potion; costs a turn.

        Potions also cure poison, so drinking one is the answer to a
        slime's bite even at full health.
        """
        if not self.player.is_alive:
            return
        templates = load_item_templates()
        carried = [
            key
            for key, count in self.inventory.items()
            if count > 0 and templates.get(key, {}).get("kind") == "potion"
        ]
        if not carried:
            self.log.append("You have no potions left.")
            return
        key = min(carried, key=lambda k: templates[k].get("heal", 0))
        self.inventory[key] -= 1
        item = item_from_template(key, templates[key], self.player.position)
        self.log.append(use_item(self.player, item))
        self._play("potion")
        self._finish_player_turn()

    def shoot(self) -> None:
        """Fire the bow at the nearest visible enemy in range; costs a turn.

        Auto-targeting keeps the controls to one key (F): the nearest
        living enemy the hero can see, within the bow's range, at least
        two tiles away, with a clear line of sight. A failed shot (no
        bow, no arrows, no legal target) spends no turn and no arrow.
        Arrows are poison-tipped, so a surviving target is poisoned.
        """
        if not self.player.is_alive:
            return
        bow = self.bow()
        if bow is None:
            self.log.append("You have no bow.")
            return
        if self.arrow_count() <= 0:
            self.log.append("You are out of arrows!")
            return
        targets = [
            enemy
            for enemy in self.enemies
            if enemy.is_alive
            and enemy.position in self.visible
            and can_ranged_attack(
                self.grid, self.player.position, enemy.position, bow.range
            )
        ]
        if not targets:
            self.log.append("No enemy in bow range with a clear shot.")
            return
        # An enemy that is aiming at the hero is the urgent target.
        target = min(
            targets,
            key=lambda enemy: (
                not enemy.aiming,
                distance(self.player.position, enemy.position),
                enemy.hp,
                enemy.position,
            ),
        )
        self.inventory["arrows"] -= 1
        self.log.append(
            resolve_attack(
                self.player,
                target,
                damage_value=bow.damage,
                status_effect=status_template(bow.status_on_hit),
                verb="shoots",
            )
        )
        self._play("enemy_death" if not target.is_alive else "shoot")
        self._finish_player_turn()

    def wait(self) -> None:
        """Wait one turn (Space) — useful to let poison work or lure foes."""
        if not self.player.is_alive:
            return
        self.log.append("You wait.")
        self._finish_player_turn()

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
        self._finish_player_turn()

    def _pick_up_items(self) -> None:
        remaining = []
        for item in self.items:
            if item.position == self.player.position:
                self.inventory[item.key] = (
                    self.inventory.get(item.key, 0) + item.amount
                )
                if item.kind == "ammo":
                    self.log.append(
                        f"You pick up {item.amount} {item.name.lower()}."
                    )
                else:
                    self.log.append(f"You pick up a {item.name}.")
                self._play("pickup")
            else:
                remaining.append(item)
        self.items = remaining

    def _announce_death(self) -> None:
        if not self.player.is_alive and not self._death_announced:
            self._death_announced = True
            self.log.append(
                f"You have fallen on level {self.level}. Press R to try again."
            )

    def _finish_player_turn(self) -> None:
        """End the hero's turn: poison ticks, then enemies act."""
        self.turn_count += 1
        self.log.extend(tick_statuses(self.player))
        if not self.player.is_alive:
            self._announce_death()
            return
        self._enemy_turns()

    def _update_fov(self) -> None:
        self.visible = compute_fov(self.grid, self.player.position, VIEW_RADIUS)
        self.explored |= self.visible

    def _enemy_turns(self) -> None:
        for enemy in self.enemies:
            if not enemy.is_alive or not self.player.is_alive:
                continue
            # Poison ticks at the start of the enemy's turn, even if it is
            # too far away to notice the hero; it may die before acting.
            messages = tick_statuses(enemy)
            if messages:
                self.log.extend(messages)
                if not enemy.is_alive:
                    enemy.aiming = False
                    self._play("enemy_death")
                    continue
            distance_to_hero = abs(
                enemy.position[0] - self.player.position[0]
            ) + abs(enemy.position[1] - self.player.position[1])
            if distance_to_hero > ENEMY_AGGRO_RANGE:
                enemy.aiming = False
                continue
            # Ranged enemies telegraph: one turn aiming (drawn as a line
            # and "!" plus a log line), then they fire only if the shot
            # is still legal. Moving out of sight, closing to melee, or
            # killing the archer all answer the telegraph.
            if enemy.ranged_range and can_ranged_attack(
                self.grid, enemy.position, self.player.position, enemy.ranged_range
            ):
                if not enemy.aiming:
                    enemy.aiming = True
                    self.log.append(f"{enemy.name} takes aim at you!")
                    self._play("aim")
                    continue
                enemy.aiming = False
                self.log.append(
                    resolve_attack(
                        enemy,
                        self.player,
                        damage_value=enemy.effective_ranged_attack,
                        verb="shoots",
                    )
                )
                self._play("player_hurt")
                continue
            enemy.aiming = False
            path = astar(self.grid, enemy.position, self.player.position)
            if len(path) > 2:
                step = path[1]
                if self.enemy_at(step) is None:
                    enemy.position = step
            elif len(path) == 2:
                self.log.append(resolve_attack(enemy, self.player))
                self._play("player_hurt")
        self._announce_death()
        if (
            self.player.is_alive
            and self.enemies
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
    # Telegraph aiming archers with a line to the hero plus a "!" marker,
    # so the threat is readable by shape and text, not color alone.
    for enemy in game.enemies:
        if enemy.is_alive and enemy.aiming and enemy.position in game.visible:
            start = (
                enemy.position[0] * TILE_SIZE + TILE_SIZE // 2,
                enemy.position[1] * TILE_SIZE + TILE_SIZE // 2,
            )
            end = (
                game.player.position[0] * TILE_SIZE + TILE_SIZE // 2,
                game.player.position[1] * TILE_SIZE + TILE_SIZE // 2,
            )
            pygame.draw.line(screen, (240, 90, 90), start, end, 2)
            marker = font.render("!", True, (255, 120, 120))
            screen.blit(marker, (start[0] - 3, start[1] - TILE_SIZE))
    for enemy in game.enemies:
        if enemy.is_alive and enemy.position in game.visible:
            _draw_fighter(screen, enemy)
    if game.player.is_alive:
        _draw_fighter(screen, game.player)

    hud_top = GRID_HEIGHT * TILE_SIZE
    pygame.draw.rect(
        screen, COLOR_HUD, (0, hud_top, GRID_WIDTH * TILE_SIZE, HUD_HEIGHT)
    )
    poison = get_status(game.player, "poison")
    poison_text = (
        f"   POISONED ({poison.turns_remaining} turns, Q cures)"
        if poison is not None
        else ""
    )
    status = (
        f"Level {game.level}   Hero HP {game.player.hp}/{game.player.max_hp}"
        f"{poison_text}   Enemies left: {sum(e.is_alive for e in game.enemies)}   "
        f"Potions: {game.potion_count()}   Arrows: {game.arrow_count()}"
    )
    controls = (
        "Arrows/WASD move/bump-attack   F shoot bow   Q drink potion   "
        "Space wait   > descend   F5 save   F9 load   R restart"
    )
    screen.blit(font.render(status, True, COLOR_TEXT), (8, hud_top + 6))
    screen.blit(font.render(controls, True, COLOR_TEXT), (8, hud_top + 26))
    for index, message in enumerate(game.log[-2:]):
        screen.blit(
            font.render(message, True, COLOR_TEXT), (8, hud_top + 50 + index * 20)
        )
    pygame.display.flip()


def _draw_fighter(screen: pygame.Surface, fighter: Fighter) -> None:
    center = (
        fighter.position[0] * TILE_SIZE + TILE_SIZE // 2,
        fighter.position[1] * TILE_SIZE + TILE_SIZE // 2,
    )
    pygame.draw.circle(screen, fighter.color, center, TILE_SIZE // 2 - 2)
    if get_status(fighter, "poison") is not None:
        # Green ring: poisoned. The HUD/log also name it in text.
        pygame.draw.circle(screen, COLOR_POISON, center, TILE_SIZE // 2 - 1, 2)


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
                elif event.key == pygame.K_f:
                    game.shoot()
                elif event.key == pygame.K_SPACE:
                    game.wait()
                elif event.key == pygame.K_F5:
                    try:
                        game.save_to_file()
                        game.log.append("Game saved.")
                    except OSError as error:
                        game.log.append(f"Could not save: {error.strerror or error}")
                elif event.key == pygame.K_F9:
                    try:
                        loaded = Game.load_from_file()
                        loaded.sounds = sounds
                        loaded.log.append("Game loaded.")
                        game = loaded
                    except (SaveError, OSError) as error:
                        game.log.append(f"Could not load: {error}")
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
