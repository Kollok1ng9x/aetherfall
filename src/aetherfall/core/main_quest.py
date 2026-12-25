"""Main quest chain: five story beats across the descent.

Pure and headless (no pygame import), like the rest of ``core/``.
The chain is fixed and deterministic -- no RNG stream is claimed,
so seeds, layouts, and spawns are identical with the quest on,
off, or abandoned; only the small beat rewards and the finale
choice touch run state, and both are named in the log.

Beats alternate reaching a depth with breaking a boss seal, so
progress rides milestones every run already passes:

1. reach depth 3, 2. defeat the depth-5 boss, 3. reach depth 8,
4. defeat the depth-10 boss, 5. defeat the depth-15 boss, which
opens the finale choice (seal / claim / leave the aether). The
quest never gates the stairs beyond the bosses' own ward, never
forces an ending -- every finale choice lets the descent
continue -- and can be skipped three ways: ``--no-quest`` at
launch, abandoning from the quest overlay, or deferring the
finale with Esc and choosing later.

All writing is original to this project. Text lives in one flat
table per language (en source, pt-BR translation, same keys),
mirroring ``core/lore.py``; lookup falls back pt -> English.
"""

from __future__ import annotations

from dataclasses import dataclass

from aetherfall.core.lore import normalize_language

QUEST_BEAT_COUNT = 5
FINALE_CHOICES = ("seal", "claim", "leave")


@dataclass(frozen=True)
class QuestBeat:
    """One beat: a depth to reach or a boss seal to break."""

    key: str
    kind: str  # "reach" or "boss"
    depth: int
    boss_kills: int  # boss defeats required (boss beats only)


QUEST_BEATS: tuple[QuestBeat, ...] = (
    QuestBeat("sunken_light", "reach", 3, 0),
    QuestBeat("first_seal", "boss", 5, 1),
    QuestBeat("deep_roads", "reach", 8, 0),
    QuestBeat("second_seal", "boss", 10, 2),
    QuestBeat("third_seal", "boss", 15, 3),
)

# Flat string table; keys must match exactly across languages
# (asserted in tests). ``beat.<key>.title/objective/story/reward``
# per beat, ``finale.<choice>.label/effect/ending`` per choice.
QUEST_TEXT: dict[str, dict[str, str]] = {
    "en": {
        "ui.title": "Main quest — the sunken light (free to read)",
        "ui.intro": (
            "The aether sank and pooled below the hill. Follow "
            "its light down: five beats, three seals, one choice "
            "at the bottom. The quest never bars the stairs."
        ),
        "ui.current": "Current objective",
        "ui.reward": "Reward",
        "ui.complete": "Quest complete",
        "ui.abandoned": (
            "You set the quest aside. The dark keeps its light; "
            "the descent is yours alone now."
        ),
        "ui.disabled": (
            "Main quest is off for this run (--quest enables it "
            "at launch). The descent is unchanged."
        ),
        "ui.finale_title": "The third seal breaks — the aether waits",
        "ui.finale_intro": (
            "Light pools at your feet, patient as deep water. "
            "Choose what the descent was for. Every choice lets "
            "you keep descending."
        ),
        "ui.finale_defer": (
            "Esc defers the choice; it waits in this page "
            "until you decide."
        ),
        "ui.abandon_hint": "9 abandons the quest (no penalty).",
        "ui.beat_done": "Quest beat complete",
        "ui.next_objective": "Next objective",
        "ui.finale_ready": (
            "The aether waits for your choice — open the quest "
            "page to decide, or defer it as long as you like."
        ),
        "beat.sunken_light.title": "The Sunken Light",
        "beat.sunken_light.objective": "Descend to depth 3",
        "beat.sunken_light.short": "depth 3",
        "beat.sunken_light.story": (
            "Below the crypt the dark changes texture. The "
            "pooled light is real, and it is deeper."
        ),
        "beat.sunken_light.reward": "a Health Potion",
        "beat.first_seal.title": "The First Seal",
        "beat.first_seal.objective": (
            "Break the first seal: defeat the depth-5 boss"
        ),
        "beat.first_seal.short": "seal I boss",
        "beat.first_seal.story": (
            "The wardens did not build the seals to keep the "
            "aether in. They built them to keep it asleep."
        ),
        "beat.first_seal.reward": "a Regeneration Potion",
        "beat.deep_roads.title": "The Deep Roads",
        "beat.deep_roads.objective": "Descend to depth 8",
        "beat.deep_roads.short": "depth 8",
        "beat.deep_roads.story": (
            "Old roads run under the hill, worn smooth by "
            "feet that never came back up."
        ),
        "beat.deep_roads.reward": "rest: heal 25% of max HP",
        "beat.second_seal.title": "The Second Seal",
        "beat.second_seal.objective": (
            "Break the second seal: defeat the depth-10 boss"
        ),
        "beat.second_seal.short": "seal II boss",
        "beat.second_seal.story": (
            "The second warden guards a door with no wall "
            "around it. The light leaks through anyway."
        ),
        "beat.second_seal.reward": "a Blink Scroll and a Smoke Bomb",
        "beat.third_seal.title": "The Third Seal",
        "beat.third_seal.objective": (
            "Break the third seal: defeat the depth-15 boss"
        ),
        "beat.third_seal.short": "seal III boss",
        "beat.third_seal.story": (
            "Three seals, three wardens, one pool of fallen "
            "light. What you do with it is the last beat."
        ),
        "beat.third_seal.reward": "the finale choice",
        "finale.seal.label": "Seal the aether",
        "finale.seal.effect": "+2 max HP and heal to full",
        "finale.seal.ending": (
            "You press the light back into the stone and the "
            "hill sighs shut above it. The dark is only dark "
            "now — and the stairs still go down."
        ),
        "finale.claim.label": "Claim the aether",
        "finale.claim.effect": "+2 attack, -4 max HP",
        "finale.claim.ending": (
            "The light climbs your arm and settles behind "
            "your eyes. It hums in your teeth. It is not a "
            "song. It is yours."
        ),
        "finale.leave.label": "Leave it sleeping",
        "finale.leave.effect": (
            "a Greater Health Potion and 12 arrows"
        ),
        "finale.leave.ending": (
            "You take only what the road needs and leave the "
            "pool to its patience. Some lights are not "
            "treasure. Some are warnings."
        ),
    },
    "pt": {
        "ui.title": "Missão principal — a luz afundada (leitura livre)",
        "ui.intro": (
            "O éter afundou e se juntou sob a colina. Siga a "
            "luz dele: cinco atos, três selos, uma escolha no "
            "fundo. A missão nunca barra as escadas."
        ),
        "ui.current": "Objetivo atual",
        "ui.reward": "Recompensa",
        "ui.complete": "Missão completa",
        "ui.abandoned": (
            "Você deixa a missão de lado. O escuro guarda a "
            "luz dele; a descida agora é só sua."
        ),
        "ui.disabled": (
            "A missão principal está desligada nesta partida "
            "(--quest liga no início). A descida não muda."
        ),
        "ui.finale_title": "O terceiro selo quebra — o éter espera",
        "ui.finale_intro": (
            "A luz se junta aos seus pés, paciente como água "
            "funda. Escolha para que foi a descida. Toda "
            "escolha deixa você continuar descendo."
        ),
        "ui.finale_defer": (
            "Esc adia a escolha; ela espera nesta página até "
            "você decidir."
        ),
        "ui.abandon_hint": "9 abandona a missão (sem punição).",
        "ui.beat_done": "Ato da missão completo",
        "ui.next_objective": "Próximo objetivo",
        "ui.finale_ready": (
            "O éter espera sua escolha — abra a página da "
            "missão para decidir, ou adie quanto quiser."
        ),
        "beat.sunken_light.title": "A Luz Afundada",
        "beat.sunken_light.objective": "Desça até a profundidade 3",
        "beat.sunken_light.short": "profundidade 3",
        "beat.sunken_light.story": (
            "Abaixo da cripta o escuro muda de textura. A luz "
            "juntada é real, e está mais fundo."
        ),
        "beat.sunken_light.reward": "uma Poção de Vida",
        "beat.first_seal.title": "O Primeiro Selo",
        "beat.first_seal.objective": (
            "Quebre o primeiro selo: derrote o chefe da "
            "profundidade 5"
        ),
        "beat.first_seal.short": "chefe do selo I",
        "beat.first_seal.story": (
            "Os guardiões não fizeram os selos para prender o "
            "éter. Fizeram para mantê-lo dormindo."
        ),
        "beat.first_seal.reward": "uma Poção de Regeneração",
        "beat.deep_roads.title": "As Estradas Fundas",
        "beat.deep_roads.objective": "Desça até a profundidade 8",
        "beat.deep_roads.short": "profundidade 8",
        "beat.deep_roads.story": (
            "Estradas velhas correm sob a colina, gastas por "
            "pés que nunca voltaram."
        ),
        "beat.deep_roads.reward": "descanso: cure 25% do HP máximo",
        "beat.second_seal.title": "O Segundo Selo",
        "beat.second_seal.objective": (
            "Quebre o segundo selo: derrote o chefe da "
            "profundidade 10"
        ),
        "beat.second_seal.short": "chefe do selo II",
        "beat.second_seal.story": (
            "O segundo guardião guarda uma porta sem parede "
            "ao redor. A luz vaza mesmo assim."
        ),
        "beat.second_seal.reward": (
            "um Pergaminho de Teleporte e uma Bomba de Fumaça"
        ),
        "beat.third_seal.title": "O Terceiro Selo",
        "beat.third_seal.objective": (
            "Quebre o terceiro selo: derrote o chefe da "
            "profundidade 15"
        ),
        "beat.third_seal.short": "chefe do selo III",
        "beat.third_seal.story": (
            "Três selos, três guardiões, uma poça de luz "
            "caída. O que fazer com ela é o último ato."
        ),
        "beat.third_seal.reward": "a escolha final",
        "finale.seal.label": "Selar o éter",
        "finale.seal.effect": "+2 de HP máximo e cura total",
        "finale.seal.ending": (
            "Você empurra a luz de volta para a pedra e a "
            "colina se fecha sobre ela com um suspiro. O "
            "escuro agora é só escuro — e as escadas ainda "
            "descem."
        ),
        "finale.claim.label": "Tomar o éter",
        "finale.claim.effect": "+2 de ataque, -4 de HP máximo",
        "finale.claim.ending": (
            "A luz sobe pelo seu braço e se acomoda atrás "
            "dos seus olhos. Ela zumbe nos seus dentes. Não "
            "é uma canção. É sua."
        ),
        "finale.leave.label": "Deixar dormindo",
        "finale.leave.effect": (
            "uma Poção de Vida Maior e 12 flechas"
        ),
        "finale.leave.ending": (
            "Você pega só o que a estrada pede e deixa a "
            "poça com a paciência dela. Algumas luzes não "
            "são tesouro. Algumas são avisos."
        ),
    },
    "es": {
        "ui.title": "Misión principal — la luz hundida (lectura libre)",
        "ui.intro": (
            "El éter se hundió y se juntó bajo la colina. Sigue "
            "su luz hacia abajo: cinco actos, tres sellos, una "
            "elección en el fondo. La misión nunca bloquea las "
            "escaleras."
        ),
        "ui.current": "Objetivo actual",
        "ui.reward": "Recompensa",
        "ui.complete": "Misión completa",
        "ui.abandoned": (
            "Dejas la misión de lado. La oscuridad guarda su "
            "luz; el descenso ahora es solo tuyo."
        ),
        "ui.disabled": (
            "La misión principal está desactivada en esta "
            "partida (--quest la activa al iniciar). El "
            "descenso no cambia."
        ),
        "ui.finale_title": "El tercer sello se rompe — el éter espera",
        "ui.finale_intro": (
            "La luz se junta a tus pies, paciente como agua "
            "profunda. Elige para qué fue el descenso. Toda "
            "elección te deja seguir bajando."
        ),
        "ui.finale_defer": (
            "Esc pospone la elección; espera en esta página "
            "hasta que decidas."
        ),
        "ui.abandon_hint": "9 abandona la misión (sin castigo).",
        "ui.beat_done": "Acto de misión completo",
        "ui.next_objective": "Siguiente objetivo",
        "ui.finale_ready": (
            "El éter espera tu elección — abre la página de la "
            "misión para decidir, o posponla cuanto quieras."
        ),
        "beat.sunken_light.title": "La luz hundida",
        "beat.sunken_light.objective": "Desciende a la profundidad 3",
        "beat.sunken_light.short": "profundidad 3",
        "beat.sunken_light.story": (
            "Bajo la cripta la oscuridad cambia de textura. La "
            "luz juntada es real, y está más abajo."
        ),
        "beat.sunken_light.reward": "una poción de salud",
        "beat.first_seal.title": "El primer sello",
        "beat.first_seal.objective": (
            "Rompe el primer sello: vence al jefe de la profundidad 5"
        ),
        "beat.first_seal.short": "jefe sello I",
        "beat.first_seal.story": (
            "Los guardianes no hicieron los sellos para guardar "
            "el éter dentro. Los hicieron para mantenerlo "
            "dormido."
        ),
        "beat.first_seal.reward": "una poción de regeneración",
        "beat.deep_roads.title": "Los caminos profundos",
        "beat.deep_roads.objective": "Desciende a la profundidad 8",
        "beat.deep_roads.short": "profundidad 8",
        "beat.deep_roads.story": (
            "Viejos caminos corren bajo la colina, alisados por "
            "pies que nunca volvieron a subir."
        ),
        "beat.deep_roads.reward": "descanso: cura 25% del HP máximo",
        "beat.second_seal.title": "El segundo sello",
        "beat.second_seal.objective": (
            "Rompe el segundo sello: vence al jefe de la profundidad 10"
        ),
        "beat.second_seal.short": "jefe sello II",
        "beat.second_seal.story": (
            "El segundo guardián cuida una puerta sin pared "
            "alrededor. La luz se escapa de todos modos."
        ),
        "beat.second_seal.reward": (
            "un pergamino de teletransporte y una bomba de humo"
        ),
        "beat.third_seal.title": "El tercer sello",
        "beat.third_seal.objective": (
            "Rompe el tercer sello: vence al jefe de la profundidad 15"
        ),
        "beat.third_seal.short": "jefe sello III",
        "beat.third_seal.story": (
            "Tres sellos, tres guardianes, un charco de luz "
            "caída. Lo que hagas con ella es el último acto."
        ),
        "beat.third_seal.reward": "la elección final",
        "finale.seal.label": "Sellar el éter",
        "finale.seal.effect": "+2 HP máximo y cura completa",
        "finale.seal.ending": (
            "Devuelves la luz a la piedra y la colina suspira "
            "al cerrarse sobre ella. La oscuridad ahora es "
            "solo oscuridad — y las escaleras siguen bajando."
        ),
        "finale.claim.label": "Reclamar el éter",
        "finale.claim.effect": "+2 de ataque, -4 HP máximo",
        "finale.claim.ending": (
            "La luz sube por tu brazo y se instala detrás de "
            "tus ojos. Zumba en tus dientes. No es una "
            "canción. Es tuya."
        ),
        "finale.leave.label": "Dejarlo dormido",
        "finale.leave.effect": (
            "una poción de salud mayor y 12 flechas"
        ),
        "finale.leave.ending": (
            "Tomas solo lo que el camino necesita y dejas el "
            "charco con su paciencia. Algunas luces no son "
            "tesoro. Algunas son advertencias."
        ),
    },
}


def quest_text(key: str, lang: str = "en") -> str:
    """One quest string; falls back to English, then to ``""``."""
    language = normalize_language(lang)
    return QUEST_TEXT[language].get(key) or QUEST_TEXT["en"].get(key, "")


def beat_satisfied(beat: QuestBeat, depth: int, boss_kills: int) -> bool:
    """Whether ``beat``'s milestone is already met."""
    if beat.kind == "boss":
        return boss_kills >= beat.boss_kills
    return depth >= beat.depth


def legacy_quest_state(depth: int) -> tuple[int, int]:
    """``(stage, boss_kills)`` inferred for a pre-quest save.

    Bosses seal every fifth floor, so standing at ``depth``
    proves every boss above it fell. The inferred stage is
    silent: no beat rewards or log lines are replayed on load,
    and a run already past depth 15 simply has the finale
    choice waiting in the quest page.
    """
    boss_kills = max(0, (depth - 1) // 5)
    stage = 0
    while stage < QUEST_BEAT_COUNT and beat_satisfied(
        QUEST_BEATS[stage], depth, boss_kills
    ):
        stage += 1
    return stage, boss_kills


def validate_quest_state(data: object) -> dict:
    """Validate the additive ``main_quest`` save field.

    Returns a plain dict with ``enabled`` / ``stage`` /
    ``boss_kills`` / ``finale_choice`` / ``abandoned``. Raises
    ``TypeError``/``ValueError`` with a readable reason for corrupt state;
    the caller wraps it in ``SaveError`` like other fields.
    """
    if not isinstance(data, dict):
        raise TypeError("Save field 'main_quest' must be an object.")
    enabled = data.get("enabled", True)
    abandoned = data.get("abandoned", False)
    for field, value in (("enabled", enabled), ("abandoned", abandoned)):
        if not isinstance(value, bool):
            raise TypeError(
                f"Save field 'main_quest.{field}' must be true or false."
            )
    stage = data.get("stage", 0)
    if (
        not isinstance(stage, int)
        or isinstance(stage, bool)
        or not 0 <= stage <= QUEST_BEAT_COUNT
    ):
        raise ValueError(
            "Save field 'main_quest.stage' must be an integer "
            f"from 0 to {QUEST_BEAT_COUNT}."
        )
    boss_kills = data.get("boss_kills", 0)
    if (
        not isinstance(boss_kills, int)
        or isinstance(boss_kills, bool)
        or not 0 <= boss_kills <= 999
    ):
        raise ValueError(
            "Save field 'main_quest.boss_kills' must be a "
            "non-negative integer."
        )
    # Stage and boss kills must agree: a completed boss beat
    # proves its boss fell, so the pair can never disagree in
    # a save the game itself wrote.
    for beat in QUEST_BEATS[:stage]:
        if beat.kind == "boss" and boss_kills < beat.boss_kills:
            raise ValueError(
                "Save field 'main_quest' claims a boss seal "
                "without the boss defeat."
            )
    choice = data.get("finale_choice")
    if choice is not None and choice not in FINALE_CHOICES:
        raise ValueError(
            "Save field 'main_quest.finale_choice' is unknown: "
            f"{choice!r}."
        )
    if choice is not None and stage < QUEST_BEAT_COUNT:
        raise ValueError(
            "Save field 'main_quest' has a finale choice "
            "before the third seal."
        )
    if abandoned and choice is not None:
        raise ValueError(
            "Save field 'main_quest' is both abandoned and "
            "finished."
        )
    return {
        "enabled": enabled,
        "stage": stage,
        "boss_kills": boss_kills,
        "finale_choice": choice,
        "abandoned": abandoned,
    }
