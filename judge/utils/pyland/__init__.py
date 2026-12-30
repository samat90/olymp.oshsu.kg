"""Levels of the PyLand game (/games/pyland/): plain data, read by the pages and by the JavaScript tests.

No Django here: scripts/dev/test_pyland.js loads this package to run every reference solution.
To add a level, add one `level(...)` call to the file of its world and run
`node scripts/dev/test_pyland.js`. Level ids are stored with the players' progress: never renumber them.
See docs/GAMES.md.
"""
from .worlds_1_3 import LEVELS as FIRST, WORLDS as FIRST_WORLDS
from .worlds_4_6 import LEVELS as SECOND, WORLDS as SECOND_WORLDS
from .worlds_7 import LEVELS as THIRD, WORLDS as THIRD_WORLDS

WORLDS = FIRST_WORLDS + SECOND_WORLDS + THIRD_WORLDS
LEVELS = FIRST + SECOND + THIRD
BY_ID = {item['id']: item for item in LEVELS}


def levels_of(world):
    return [item for item in LEVELS if item['world'] == world]


def next_id(level_id):
    ids = [item['id'] for item in LEVELS]
    position = ids.index(level_id) + 1
    return ids[position] if position < len(ids) else None
