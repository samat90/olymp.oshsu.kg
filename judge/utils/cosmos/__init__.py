"""Missions of «Код Вселенной» (/games/cosmos/): plain data, read by the pages and by the JavaScript tests.

No Django here: scripts/dev/test_cosmos.js loads this package to run every reference solution.
Mission ids are stored with the players' progress: never renumber them. See docs/GAMES.md.
"""
from .levels import LEVELS
from .missions_1_3 import MISSIONS as FIRST
from .missions_4_6 import MISSIONS as SECOND

MISSIONS = FIRST + SECOND
BY_ID = {item['id']: item for item in MISSIONS}


def missions_of(level):
    return [item for item in MISSIONS if item['level'] == level]


def next_id(mission_id):
    ids = [item['id'] for item in MISSIONS]
    position = ids.index(mission_id) + 1
    return ids[position] if position < len(ids) else None
