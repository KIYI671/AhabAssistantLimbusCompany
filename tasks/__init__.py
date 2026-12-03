from module.game_data.sinners import SINNERS
from module.game_data.systems import SYSTEMS

all_systems = {index: system.key for index, system in enumerate(SYSTEMS)}
observe_system = all_systems | {4: all_systems[5], 5: all_systems[4]}
all_sinners_name = [sinner.key for sinner in SINNERS]
all_sinners_name_zh = [sinner.ocr_name_zh for sinner in SINNERS]

all_sinner = {
    "YiSang": 1,
    "Faust": 2,
    "DonQuixote": 3,
    "Ryoshu": 4,
    "Meursault": 5,
    "HongLu": 6,
    "Heathcliff": 7,
    "Ishmael": 8,
    "Rodion": 9,
    "Dante": 10,
    "Sinclair": 11,
    "Outis": 12,
    "Gregor": 13,
}

start_gift = {
    0: [1, 2, 3],
    1: [1, 3, 2],
    2: [2, 1, 3],
    3: [2, 3, 1],
    4: [3, 1, 2],
    5: [3, 2, 1],
}
system_cn_zh = {system.key: system.ocr_name_zh for system in SYSTEMS}

sins = {  # bgr values
    "wrath": (0, 0, 254),
    "gloom": (239, 197, 26),
    "sloth": (49, 205, 251),
    "lust": (0, 108, 254),
    "pride": (213, 75, 1),
    "gluttony": (1, 228, 146),
    "envy": (222, 1, 150),
}
