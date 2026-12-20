"""Lore and flavor text: intro, biomes, bosses, items, epitaphs.

Pure and headless (no pygame import), like the rest of ``core/``.
Every string lives in one flat table keyed by a stable dotted key
(``intro.1``, ``biome.ember_halls.2``, ``item.blink_scroll`` ...),
so the table drops straight into a future i18n string table: the
English text is the source, ``pt`` carries a full pt-BR
translation, and lookup falls back pt -> English -> "" so a
missing translation can never crash or blank the game. (The
pt-BR i18n branch had not merged when this landed; when it does,
``lang`` here is the same preference it threads through ``Game``.)

Lore is presentation only. Variants are picked by plain arithmetic
on depth/seed/kills -- never an RNG stream -- so seeds, spawns,
saves, and rules are identical with lore on or off, in either
language. All writing is original to this project.
"""

from __future__ import annotations

LANGUAGES = ("en", "pt")
DEFAULT_LANGUAGE = "en"


def normalize_language(value: object) -> str:
    """``en``/``pt`` from loose input (``pt-BR``, ``en_US``...)."""
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    head = value.strip().lower().replace("_", "-").split("-")[0]
    return head if head in LANGUAGES else DEFAULT_LANGUAGE


# Flat string table. Keys must match exactly across languages
# (asserted in tests); add new lore to both tables together.
LORE: dict[str, dict[str, str]] = {
    "en": {
        "intro.title": "Aetherfall — the descent",
        "intro.1": "When the aether fell, it did not scatter. It sank,",
        "intro.2": "pooling in the dark under the hill, and the things",
        "intro.3": "that drank from it learned to guard the stairs.",
        "intro.4": "You are the next to climb down after it. Every",
        "intro.5": "fifth floor, a warden's seal bars the way deeper.",
        "intro.6": "Break the seal. Take what the dark is keeping.",
        "intro.footer": "Any key skips. F7 reopens this page in game.",
        "ui.here": "Here",
        "ui.carried": "Field notes on what you carry",
        "ui.carried_none": "You carry nothing worth a note yet.",
        "ui.more": "and {count} more, unremarked.",
        "ui.lore_on": "Lore: on (F7 reads; --no-lore silences it).",
        "ui.lore_off": "Lore: off. The dark keeps its counsel.",
        "biome.stone_crypt.1": (
            "Names were chiseled here once; the dust has "
            "filled every letter."
        ),
        "biome.stone_crypt.2": (
            "Something swept these floors, long ago, and "
            "never came back for the broom."
        ),
        "biome.mossy_depths.1": (
            "The moss glows where your torch has not reached, "
            "as if remembering light."
        ),
        "biome.mossy_depths.2": (
            "Water ticks somewhere below, patient as a clock "
            "that only counts down."
        ),
        "biome.ember_halls.1": (
            "The coals in the walls breathe slow. Do not "
            "breathe with them."
        ),
        "biome.ember_halls.2": (
            "Old scorch marks climb the pillars, hand over "
            "hand, toward the ceiling."
        ),
        "biome.frost_vault.1": (
            "Frost feathers the stone in patterns too regular "
            "to be weather."
        ),
        "biome.frost_vault.2": (
            "Your footsteps come back to you a moment late, "
            "as if the cold were listening."
        ),
        "biome.aether_deep.1": (
            "Violet light leaks from the cracks and does not "
            "fall on anything."
        ),
        "biome.aether_deep.2": (
            "This deep, the aether hums in your teeth. "
            "It is not a song. It is a warning."
        ),
        "boss.aether_warden.arrival": (
            "The Aether Warden speaks without moving: "
            "\"The seal holds. You will not.\""
        ),
        "boss.aether_warden.defeat": (
            "The Warden folds like a closing door. "
            "\"Then go,\" it sighs. \"It is hungry below.\""
        ),
        "boss.pyre_tyrant.arrival": (
            "The Pyre Tyrant laughs through the smoke: "
            "\"Little candle. Come and be lit.\""
        ),
        "boss.pyre_tyrant.defeat": (
            "The Tyrant gutters out, still grinning: "
            "\"Burn brighter than me, then.\""
        ),
        "item.health_potion": "Tastes of cherries and iron.",
        "item.greater_health_potion": (
            "The cork is sealed with wax and a warning."
        ),
        "item.elixir_of_vigor": (
            "It hums faintly against the glass, eager."
        ),
        "item.regeneration_potion": (
            "Green as pond water, kind as spring rain."
        ),
        "item.short_bow": (
            "Someone carved notches for every floor survived."
        ),
        "item.arrows": "Fletched with bat wing and stubbornness.",
        "item.stun_bomb": "It rattles like a jar of angry bees.",
        "item.leather_armor": "Smells of smoke, sweat, and luck.",
        "item.chainmail": "A thousand rings, each one a small promise.",
        "item.plate_armor": "Heavy as a church door. Twice as honest.",
        "item.dagger": "Balanced for throwing, kept for emergencies.",
        "item.sword": "The edge is nicked in the shape of old arguments.",
        "item.axe": "Made for doors. Persuaded to try monsters.",
        "item.blink_scroll": "The ink moves when you are not looking.",
        "item.frost_bomb": "Cold enough to ache through the glove.",
        "item.brass_key": "Warm, though nothing here should be.",
        "item.smoke_bomb": "Smells of wet leaves and bad decisions.",
        "epitaph.1": "The dark keeps what it catches.",
        "epitaph.2": "Here the stairs ran out of mercy.",
        "epitaph.3": "Another notch on the Warden's door.",
        "epitaph.4": "The aether hums a little louder now.",
        "epitaph.5": "Brave, brief, and below.",
        "epitaph.6": "The moss will write the rest.",
        "epitaph.7": "So deep, and still not deep enough.",
        "epitaph.8": "The hill closes over one more name.",
    },
    "pt": {
        "intro.title": "Aetherfall — a descida",
        "intro.1": "Quando o éter caiu, ele não se espalhou. Afundou,",
        "intro.2": "juntando-se no escuro sob a colina, e as coisas",
        "intro.3": "que beberam dele aprenderam a guardar as escadas.",
        "intro.4": "Você é o próximo a descer atrás dele. A cada",
        "intro.5": "quinto andar, o selo de um guardião barra o caminho.",
        "intro.6": "Quebre o selo. Tome o que o escuro está guardando.",
        "intro.footer": "Qualquer tecla pula. F7 reabre esta página.",
        "ui.here": "Aqui",
        "ui.carried": "Notas sobre o que você carrega",
        "ui.carried_none": "Você ainda não carrega nada digno de nota.",
        "ui.more": "e mais {count}, sem comentários.",
        "ui.lore_on": "História: ligada (F7 lê; --no-lore silencia).",
        "ui.lore_off": "História: desligada. O escuro guarda o conselho.",
        "biome.stone_crypt.1": (
            "Nomes foram talhados aqui um dia; a poeira "
            "preencheu cada letra."
        ),
        "biome.stone_crypt.2": (
            "Algo varreu estes pisos, há muito tempo, e "
            "nunca voltou para buscar a vassoura."
        ),
        "biome.mossy_depths.1": (
            "O musgo brilha onde sua tocha não alcançou, "
            "como se lembrasse da luz."
        ),
        "biome.mossy_depths.2": (
            "Água pinga em algum lugar abaixo, paciente como "
            "um relógio que só conta para trás."
        ),
        "biome.ember_halls.1": (
            "As brasas nas paredes respiram devagar. "
            "Não respire com elas."
        ),
        "biome.ember_halls.2": (
            "Marcas antigas de queimadura sobem pelos pilares, "
            "mão sobre mão, até o teto."
        ),
        "biome.frost_vault.1": (
            "A geada desenha na pedra padrões regulares demais "
            "para ser só o clima."
        ),
        "biome.frost_vault.2": (
            "Seus passos voltam para você um instante depois, "
            "como se o frio estivesse ouvindo."
        ),
        "biome.aether_deep.1": (
            "Luz violeta vaza das rachaduras e não cai "
            "sobre coisa alguma."
        ),
        "biome.aether_deep.2": (
            "Tão fundo, o éter zumbe nos seus dentes. "
            "Não é uma canção. É um aviso."
        ),
        "boss.aether_warden.arrival": (
            "O Guardião do Éter fala sem se mover: "
            "\"O selo aguenta. Você, não.\""
        ),
        "boss.aether_warden.defeat": (
            "O Guardião se dobra como uma porta se fechando. "
            "\"Então vá\", suspira. \"Há fome lá embaixo.\""
        ),
        "boss.pyre_tyrant.arrival": (
            "O Tirano da Pira ri através da fumaça: "
            "\"Velinha. Venha ser acesa.\""
        ),
        "boss.pyre_tyrant.defeat": (
            "O Tirano se apaga, ainda sorrindo: "
            "\"Queime mais forte que eu, então.\""
        ),
        "item.health_potion": "Tem gosto de cereja e ferro.",
        "item.greater_health_potion": (
            "A rolha é selada com cera e um aviso."
        ),
        "item.elixir_of_vigor": (
            "Ele zumbe baixinho contra o vidro, ansioso."
        ),
        "item.regeneration_potion": (
            "Verde como água de lago, gentil como chuva de primavera."
        ),
        "item.short_bow": (
            "Alguém entalhou marcas para cada andar sobrevivido."
        ),
        "item.arrows": "Feitas com asa de morcego e teimosia.",
        "item.stun_bomb": "Chacoalha como um pote de abelhas bravas.",
        "item.leather_armor": "Cheira a fumaça, suor e sorte.",
        "item.chainmail": "Mil anéis, cada um uma pequena promessa.",
        "item.plate_armor": "Pesada como porta de igreja. Honesta em dobro.",
        "item.dagger": "Equilibrada para arremesso, guardada para emergências.",
        "item.sword": "O fio tem marcas no formato de velhas discussões.",
        "item.axe": "Feito para portas. Convencido a tentar monstros.",
        "item.blink_scroll": "A tinta se move quando você não está olhando.",
        "item.frost_bomb": "Fria o bastante para doer através da luva.",
        "item.brass_key": "Morna, embora nada aqui devesse estar.",
        "item.smoke_bomb": "Cheira a folhas molhadas e más decisões.",
        "epitaph.1": "O escuro guarda o que ele pega.",
        "epitaph.2": "Aqui as escadas ficaram sem piedade.",
        "epitaph.3": "Outra marca na porta do Guardião.",
        "epitaph.4": "O éter zumbe um pouco mais alto agora.",
        "epitaph.5": "Corajoso, breve, e lá embaixo.",
        "epitaph.6": "O musgo escreverá o resto.",
        "epitaph.7": "Tão fundo, e ainda não fundo o bastante.",
        "epitaph.8": "A colina se fecha sobre mais um nome.",
    },
}

INTRO_KEYS = tuple(f"intro.{index}" for index in range(1, 7))
EPITAPH_COUNT = 8
BIOME_VARIANTS = 2


def lore_text(key: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """One lore string; falls back to English, then to ``""``."""
    language = normalize_language(lang)
    return LORE[language].get(key) or LORE["en"].get(key, "")


def lore_keys() -> tuple[str, ...]:
    """Every key in the English source table, sorted."""
    return tuple(sorted(LORE["en"]))


def intro_lines(lang: str = DEFAULT_LANGUAGE) -> list[str]:
    """Intro overlay text: title, story lines, skip footer."""
    return [
        lore_text("intro.title", lang),
        *(lore_text(key, lang) for key in INTRO_KEYS),
        lore_text("intro.footer", lang),
    ]


def biome_lore(
    biome_key: str, depth: int, lang: str = DEFAULT_LANGUAGE
) -> str:
    """Flavor line for descending into ``biome_key`` at ``depth``.

    The variant rotates each time the biome band comes around
    again (every ten depths), so a second visit reads fresh
    without any RNG. Unknown biomes (modded data) get ``""``.
    """
    cycle = (max(1, depth) - 1) // 10
    variant = cycle % BIOME_VARIANTS + 1
    return lore_text(f"biome.{biome_key}.{variant}", lang)


def boss_taunt(
    boss_key: str, moment: str, lang: str = DEFAULT_LANGUAGE
) -> str:
    """Boss line for ``moment`` (``arrival`` / ``defeat``)."""
    if moment not in ("arrival", "defeat"):
        return ""
    return lore_text(f"boss.{boss_key}.{moment}", lang)


def item_flavor(item_key: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """One-line flavor for an item key; ``""`` when unknown."""
    return lore_text(f"item.{item_key}", lang)


def epitaph(
    seed: int, depth: int, kills: int, lang: str = DEFAULT_LANGUAGE
) -> str:
    """Death epitaph, stable for a given run (seed/depth/kills)."""
    index = (seed + depth * 7 + kills * 13) % EPITAPH_COUNT + 1
    return lore_text(f"epitaph.{index}", lang)
