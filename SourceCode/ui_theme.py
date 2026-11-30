"""석재 미궁 UI의 공통 에셋, 색과 간격."""
from pathlib import Path

ART_DIR = Path('sprite/ui/stone_maze')
ICONS = {name: (index%4*64, index//4*64, 64, 64)
         for index, name in enumerate(('health', 'stamina', 'day', 'night',
                                       'dawn', 'map', 'position', 'interact',
                                       'start', 'controls', 'exit', 'restart'))}

GAP = 8
SAFE = 16
SURFACE = (18,21,21)
RULE = (72,76,68)
TEXT = (239,230,210)
MUTED = (190,191,178)
BRASS = (177,148,94)
FOCUS = (245,209,139)
DANGER = (241,147,123)
HEALTH = (185,92,72)
STAMINA = (143,160,111)
TRACK = (35,32,29)
MAP_INSET = (12,16,16)
MAP_GRID = (30,35,33)
