"""Lore and flavor text: intro, biomes, bosses, items, epitaphs.

Pure and headless (no pygame import), like the rest of ``core/``.
Every string lives in one flat table keyed by a stable dotted key
(``intro.1``, ``biome.ember_halls.2``, ``item.blink_scroll`` ...),
so the table drops straight into a future i18n string table: the
English text is the source, ``pt`` carries a full pt-BR
translation and ``es`` a full Spanish one, and lookup falls
back to English -> "" so a
missing translation can never crash or blank the game. (The
pt-BR i18n branch had not merged when this landed; when it does,
``lang`` here is the same preference it threads through ``Game``.)

Lore is presentation only. Variants are picked by plain arithmetic
on depth/seed/kills -- never an RNG stream -- so seeds, spawns,
saves, and rules are identical with lore on or off, in either
language. All writing is original to this project.
"""

from __future__ import annotations

LANGUAGES = ("en", "pt", "es")
LANGUAGE_NAMES = {"en": "English", "pt": "Português", "es": "Español"}
DEFAULT_LANGUAGE = "en"


def normalize_language(value: object) -> str:
    """``en``/``pt``/``es`` from loose input (``pt-BR``, ``es_ES``...)."""
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    head = value.strip().lower().replace("_", "-").split("-")[0]
    return head if head in LANGUAGES else DEFAULT_LANGUAGE


def next_language(value: object) -> str:
    """Next language in the en -> pt -> es cycle (wraps)."""
    current = normalize_language(value)
    return LANGUAGES[(LANGUAGES.index(current) + 1) % len(LANGUAGES)]


# Flat string table. Keys must match exactly across languages
# (asserted in tests); add new lore to every table together.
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
        "biome.verdant_deep.1": (
            "The water here stands green and still, and does "
            "not ripple when you wade."
        ),
        "biome.verdant_deep.2": (
            "Roots drank the mortar from these walls; the "
            "stones stay up out of habit."
        ),
        "weather.ashfall": (
            "Ash falls here like slow snow that remembers "
            "the fire."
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
        "boss.frost_revenant.arrival": (
            "The Rime Revenant breathes out a slow fog: "
            "\"You are warm. I remember warm.\""
        ),
        "boss.frost_revenant.defeat": (
            "The Revenant thaws into still water. "
            "\"Thank you,\" it whispers. \"It was so cold.\""
        ),
        "boss.gloom_herald.arrival": (
            "The Gloom Herald tolls its bell once, for you: "
            "\"I mark the ground you stand on. Mind it.\""
        ),
        "boss.gloom_herald.defeat": (
            "The bell falls silent mid-toll. "
            "\"Then ring it yourself,\" the Herald sighs, "
            "\"when your turn comes.\""
        ),
        "boss.embermancer.arrival": (
            "The Embermancer raises its brazier high: "
            "\"Stand still, little moth. "
            "The floor is already burning.\""
        ),
        "boss.embermancer.defeat": (
            "The brazier tips and gutters out. "
            "\"Cold,\" the Embermancer whispers. "
            "\"So cold, so soon.\""
        ),
        "boss.null_sovereign.arrival": (
            "The Null Sovereign inclines its crown: "
            "\"Twenty floors. How persistent. How brief.\""
        ),
        "boss.null_sovereign.defeat": (
            "The crown cracks like thin ice. "
            "\"Then the deep is yours,\" it whispers. "
            "\"Mind it does not keep you.\""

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
        "item.vitality_amulet": "The stone inside beats, slowly, in time with yours.",
        "item.wardstone_amulet": "Cold to the touch, and the cold stands guard.",
        "item.gilded_amulet": "It has never once been sold for what it is worth.",
        "item.briar_amulet": "The thorns only ever point outward. Mostly.",
        "item.dagger": "Balanced for throwing, kept for emergencies.",
        "item.sword": "The edge is nicked in the shape of old arguments.",
        "item.axe": "Made for doors. Persuaded to try monsters.",
        "item.short_spear": "A spear cut down for close halls; it still reaches.",
        "item.spear": "Two tiles of argument, settled from a safe distance.",
        "item.war_spear": "Its leaf blade was quenched in well water and old grudges.",
        "item.blink_scroll": "The ink moves when you are not looking.",
        "item.frost_bomb": "Cold enough to ache through the glove.",
        "item.brass_key": "Warm, though nothing here should be.",
        "item.smoke_bomb": "Smells of wet leaves and bad decisions.",
        "item.haste_draught": "Your heartbeat files a complaint.",
        "item.adrenaline_draught": "Five turns of thunder, then the bill.",
        "item.briar_draught": "Hug the cactus back.",
        "item.stone_skin_elixir": "Tastes of quarry dust and patience.",
        "item.reveal_scroll": "Every secret, announced at full volume.",
        "item.mapping_scroll": "It charts every hall, but keeps their secrets.",
        "item.throwing_knives": "Balanced blades — the bow is not the only way to reach out.",
        "item.poison_arrows": "Handle by the fletching. Only the fletching.",
        "item.antidote": "Bitter, green, and mercifully fast.",
        "item.ward_charm": "It hums when the dark leans close.",
        "item.hearty_feast": "Still warm. Nobody asks how.",

        "item.sunblood_tonic": "Warm as noon, and twice as kind.",
        "item.tempest_bomb": "It crackles with weather that has not happened yet.",
        "item.vanishing_scroll": "The last line reads: now you do not.",
        "item.dense_smoke_bomb": "Packed tight enough to lose a corridor in.",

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
        "biome.verdant_deep.1": (
            "A água aqui está verde e parada, e não ondula "
            "quando você a atravessa."
        ),
        "biome.verdant_deep.2": (
            "As raízes beberam a argamassa destas paredes; "
            "as pedras se mantêm por hábito."
        ),
        "weather.ashfall": (
            "A cinza cai aqui como neve lenta que ainda "
            "se lembra do fogo."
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
        "boss.frost_revenant.arrival": (
            "O Espectro do Gelo solta uma névoa lenta: "
            "\"Você está quente. Eu lembro do calor.\""
        ),
        "boss.frost_revenant.defeat": (
            "O Espectro derrete em água parada. "
            "\"Obrigado\", sussurra. \"Estava tão frio.\""
        ),
        "boss.gloom_herald.arrival": (
            "O Arauto do Luto toca seu sino uma vez, para você: "
            "\"Eu marco o chão sob seus pés. Cuidado com ele.\""
        ),
        "boss.gloom_herald.defeat": (
            "O sino silencia no meio do toque. "
            "\"Então toque você mesmo\", suspira o Arauto, "
            "\"quando chegar a sua vez.\""
        ),
        "boss.embermancer.arrival": (
            "O Mago das Brasas ergue seu braseiro bem alto: "
            "\"Fique parado, mariposinha. "
            "O chão já está queimando.\""
        ),
        "boss.embermancer.defeat": (
            "O braseiro tomba e se apaga. "
            "\"Frio\", sussurra o Mago das Brasas. "
            "\"Tão frio, tão cedo.\""
        ),
        "boss.null_sovereign.arrival": (
            "O Soberano Nulo inclina a coroa: "
            "\"Vinte andares. Que persistência. Que brevidade.\""
        ),
        "boss.null_sovereign.defeat": (
            "A coroa racha como gelo fino. "
            "\"Então o fundo é seu\", sussurra. "
            "\"Cuidado para ele não ficar com você.\""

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
        "item.vitality_amulet": "A pedra lá dentro pulsa, devagar, no ritmo da sua.",
        "item.wardstone_amulet": "Fria ao toque, e o frio monta guarda.",
        "item.gilded_amulet": "Nunca foi vendido pelo que realmente vale.",
        "item.briar_amulet": "Os espinhos só apontam para fora. Quase sempre.",
        "item.dagger": "Equilibrada para arremesso, guardada para emergências.",
        "item.sword": "O fio tem marcas no formato de velhas discussões.",
        "item.axe": "Feito para portas. Convencido a tentar monstros.",
        "item.short_spear": "Uma lança cortada para corredores estreitos; ainda alcança.",
        "item.spear": "Dois passos de argumento, resolvidos a uma distância segura.",
        "item.war_spear": "Sua lâmina em folha foi temperada em água de poço e velhos rancores.",
        "item.blink_scroll": "A tinta se move quando você não está olhando.",
        "item.frost_bomb": "Fria o bastante para doer através da luva.",
        "item.brass_key": "Morna, embora nada aqui devesse estar.",
        "item.smoke_bomb": "Cheira a folhas molhadas e más decisões.",
        "item.haste_draught": "Seu coração registra uma reclamação.",
        "item.adrenaline_draught": "Cinco turnos de trovão, depois a conta.",
        "item.briar_draught": "Abrace o cacto de volta.",
        "item.stone_skin_elixir": "Tem gosto de poeira de pedreira e paciência.",
        "item.reveal_scroll": "Cada segredo, anunciado em volume máximo.",
        "item.mapping_scroll": "Ele mapeia cada corredor, mas guarda os segredos deles.",
        "item.throwing_knives": "Lâminas equilibradas — o arco não é o único jeito de alcançar longe.",
        "item.poison_arrows": "Segure pelas penas. Só pelas penas.",
        "item.antidote": "Amargo, verde e misericordiosamente rápido.",
        "item.ward_charm": "Ele zumbe quando o escuro se aproxima.",
        "item.hearty_feast": "Ainda quente. Ninguém pergunta como.",

        "item.sunblood_tonic": "Morno como meio-dia, e duas vezes mais gentil.",
        "item.tempest_bomb": "Estala com um tempo que ainda não aconteceu.",
        "item.vanishing_scroll": "A última linha diz: agora você não está.",
        "item.dense_smoke_bomb": "Compacta o bastante para perder um corredor nela.",

        "epitaph.1": "O escuro guarda o que ele pega.",
        "epitaph.2": "Aqui as escadas ficaram sem piedade.",
        "epitaph.3": "Outra marca na porta do Guardião.",
        "epitaph.4": "O éter zumbe um pouco mais alto agora.",
        "epitaph.5": "Corajoso, breve, e lá embaixo.",
        "epitaph.6": "O musgo escreverá o resto.",
        "epitaph.7": "Tão fundo, e ainda não fundo o bastante.",
        "epitaph.8": "A colina se fecha sobre mais um nome.",
    },
    "es": {
        "intro.title": "Aetherfall — el descenso",
        "intro.1": "Cuando el éter cayó, no se dispersó. Se hundió,",
        "intro.2": "acumulándose en la oscuridad bajo la colina, y las cosas",
        "intro.3": "que bebieron de él aprendieron a guardar las escaleras.",
        "intro.4": "Eres el siguiente en bajar tras él. Cada",
        "intro.5": "quinto piso, el sello de un guardián bloquea el paso.",
        "intro.6": "Rompe el sello. Toma lo que la oscuridad guarda.",
        "intro.footer": "Cualquier tecla salta. F7 reabre esta página.",
        "ui.here": "Aquí",
        "ui.carried": "Notas sobre lo que llevas",
        "ui.carried_none": "Aún no llevas nada digno de nota.",
        "ui.more": "y {count} más, sin comentario.",
        "ui.lore_on": "Historia: activada (F7 lee; --no-lore la silencia).",
        "ui.lore_off": "Historia: desactivada. La oscuridad guarda su consejo.",
        "biome.stone_crypt.1": (
            "Aquí se tallaron nombres una vez; el polvo ha "
            "llenado cada letra."
        ),
        "biome.stone_crypt.2": (
            "Algo barrió estos pisos, hace mucho, y nunca "
            "volvió por la escoba."
        ),
        "biome.mossy_depths.1": (
            "El musgo brilla donde tu antorcha no ha llegado, "
            "como si recordara la luz."
        ),
        "biome.mossy_depths.2": (
            "El agua gotea en algún lugar abajo, paciente como "
            "un reloj que solo cuenta hacia atrás."
        ),
        "biome.ember_halls.1": (
            "Las brasas en las paredes respiran despacio. "
            "No respires con ellas."
        ),
        "biome.ember_halls.2": (
            "Viejas marcas de quemadura suben por los pilares, "
            "mano sobre mano, hacia el techo."
        ),
        "biome.frost_vault.1": (
            "La escarcha dibuja en la piedra patrones demasiado "
            "regulares para ser el clima."
        ),
        "biome.frost_vault.2": (
            "Tus pasos vuelven a ti un instante tarde, como si "
            "el frío estuviera escuchando."
        ),
        "biome.aether_deep.1": (
            "Luz violeta se filtra por las grietas y no cae "
            "sobre nada."
        ),
        "biome.aether_deep.2": (
            "A esta profundidad, el éter zumba en tus dientes. "
            "No es una canción. Es una advertencia."
        ),
        "biome.verdant_deep.1": (
            "El agua aquí está verde y quieta, y no se "
            "ondula cuando la vadeas."
        ),
        "biome.verdant_deep.2": (
            "Las raíces bebieron el mortero de estas paredes; "
            "las piedras se sostienen por costumbre."
        ),
        "weather.ashfall": (
            "La ceniza cae aquí como nieve lenta que aún "
            "recuerda el fuego."
        ),
        "boss.aether_warden.arrival": (
            "El Guardián del Éter habla sin moverse: "
            "\"El sello aguanta. Tú no.\""
        ),
        "boss.aether_warden.defeat": (
            "El Guardián se pliega como una puerta al cerrarse. "
            "\"Entonces ve\", suspira. \"Abajo hay hambre.\""
        ),
        "boss.pyre_tyrant.arrival": (
            "El Tirano de la Pira ríe entre el humo: "
            "\"Velita. Ven a que te encienda.\""
        ),
        "boss.pyre_tyrant.defeat": (
            "El Tirano se apaga, aún sonriendo: "
            "\"Arde más fuerte que yo, entonces.\""
        ),
        "boss.frost_revenant.arrival": (
            "El Espectro de la Escarcha exhala una niebla lenta: "
            "\"Tú tienes calor. Yo recuerdo el calor.\""
        ),
        "boss.frost_revenant.defeat": (
            "El Espectro se derrite en agua quieta. "
            "\"Gracias\", susurra. \"Hacía tanto frío.\""
        ),
        "boss.gloom_herald.arrival": (
            "El Heraldo de la Penumbra tañe su campana una vez, "
            "por ti: \"Marco el suelo bajo tus pies. Cuídalo.\""
        ),
        "boss.gloom_herald.defeat": (
            "La campana se apaga a mitad del tañido. "
            "\"Tócala tú, entonces\", suspira el Heraldo, "
            "\"cuando llegue tu turno.\""
        ),
        "boss.embermancer.arrival": (
            "El Mago de las Brasas alza su brasero bien alto: "
            "\"Quédate quieto, polillita. "
            "El suelo ya está ardiendo.\""
        ),
        "boss.embermancer.defeat": (
            "El brasero se vuelca y se apaga. "
            "\"Frío\", susurra el Mago de las Brasas. "
            "\"Tan frío, tan pronto.\""
        ),
        "boss.null_sovereign.arrival": (
            "El Soberano Nulo inclina su corona: "
            "\"Veinte pisos. Qué persistencia. Qué brevedad.\""
        ),
        "boss.null_sovereign.defeat": (
            "La corona se agrieta como hielo fino. "
            "\"Entonces el fondo es tuyo\", susurra. "
            "\"Cuida que no se quede contigo.\""
        ),
        "item.health_potion": "Sabe a cerezas y hierro.",
        "item.greater_health_potion": (
            "El corcho está sellado con cera y una advertencia."
        ),
        "item.elixir_of_vigor": (
            "Zumba suavemente contra el vidrio, ansioso."
        ),
        "item.regeneration_potion": (
            "Verde como agua de estanque, amable como lluvia de primavera."
        ),
        "item.short_bow": (
            "Alguien talló muescas por cada piso sobrevivido."
        ),
        "item.arrows": "Hechas con ala de murciélago y terquedad.",
        "item.stun_bomb": "Suena como un frasco de abejas furiosas.",
        "item.antidote": "Amargo, verde y misericordiosamente rápido.",
        "item.dense_smoke_bomb": (
            "Tan compacta que puedes perder un pasillo dentro."
        ),
        "item.haste_draught": "Tu corazón presenta una queja formal.",
        "item.adrenaline_draught": "Cinco turnos de trueno; luego, la factura.",
        "item.briar_draught": "Abraza el cactus de vuelta.",
        "item.hearty_feast": "Aún caliente. Nadie pregunta cómo.",
        "item.poison_arrows": (
            "Agárralas por las plumas. Solo por las plumas."
        ),
        "item.reveal_scroll": "Cada secreto, anunciado a todo volumen.",
        "item.mapping_scroll": "Dibuja cada pasillo, pero guarda sus secretos.",
        "item.throwing_knives": "Hojas equilibradas: el arco no es la única forma de llegar lejos.",
        "item.stone_skin_elixir": "Sabe a polvo de cantera y paciencia.",
        "item.sunblood_tonic": (
            "Cálido como el mediodía, y el doble de amable."
        ),
        "item.tempest_bomb": (
            "Crepita con un clima que aún no ha ocurrido."
        ),
        "item.vanishing_scroll": "La última línea dice: ahora no estás.",
        "item.ward_charm": "Zumbe cuando la oscuridad se acerca.",
        "item.leather_armor": "Huele a humo, sudor y suerte.",
        "item.chainmail": "Mil anillos, cada uno una pequeña promesa.",
        "item.plate_armor": "Pesada como puerta de iglesia. Honesta por partida doble.",
        "item.vitality_amulet": "La piedra interior late, despacio, al ritmo de la tuya.",
        "item.wardstone_amulet": "Fría al tacto, y el frío monta guardia.",
        "item.gilded_amulet": "Nunca se ha vendido por lo que realmente vale.",
        "item.briar_amulet": "Las espinas solo apuntan hacia fuera. Casi siempre.",
        "item.dagger": "Equilibrada para lanzar, guardada para emergencias.",
        "item.sword": "El filo tiene muescas con forma de viejas discusiones.",
        "item.axe": "Hecha para puertas. Convencida de probar monstruos.",
        "item.short_spear": "Una lanza recortada para pasillos estrechos; aún alcanza.",
        "item.spear": "Dos pasos de argumento, resueltos desde una distancia segura.",
        "item.war_spear": "Su amplia hoja fue templada en agua de pozo y viejos rencores.",
        "item.blink_scroll": "La tinta se mueve cuando no miras.",
        "item.frost_bomb": "Tan fría que duele a través del guante.",
        "item.brass_key": "Tibia, aunque nada aquí debería estarlo.",
        "item.smoke_bomb": "Huele a hojas mojadas y malas decisiones.",
        "epitaph.1": "La oscuridad guarda lo que atrapa.",
        "epitaph.2": "Aquí las escaleras se quedaron sin piedad.",
        "epitaph.3": "Otra muesca en la puerta del Guardián.",
        "epitaph.4": "El éter zumba un poco más fuerte ahora.",
        "epitaph.5": "Valiente, breve, y abajo.",
        "epitaph.6": "El musgo escribirá el resto.",
        "epitaph.7": "Tan profundo, y aún no lo bastante.",
        "epitaph.8": "La colina se cierra sobre un nombre más.",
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
