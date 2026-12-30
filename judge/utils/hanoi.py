"""«Ханойская башня»: the variants and levels of the game.

The rules, the moves and the check of a program live in resources/games/hanoi/core.js and run in the browser; the
server needs only the levels and the fewest moves of each, to keep the saved results honest.
A level is `<variant>-<number of disks>`; the ids are kept in the players' progress, do not rename them.
"""

# key, title, rule (ru, ky), colour, icon, rods, numbers of disks
VARIANTS = (
    {'key': 'classic', 'title': ('Классика', 'Классика'),
     'rule': ('Собери башню на C', 'Мунараны C таякчасына чогулт'),
     'color': '#2563d8', 'icon': 'fa-bars', 'rods': 3, 'sizes': (3, 4, 5, 6, 7, 8)},
    {'key': 'adjacent', 'title': ('Соседние стержни', 'Коңшу таякчалар'),
     'rule': ('Только между соседними: A ↔ B ↔ C', 'Коңшулардын ортосунда гана: A ↔ B ↔ C'),
     'color': '#1f9d57', 'icon': 'fa-exchange', 'rods': 3, 'sizes': (2, 3, 4, 5)},
    {'key': 'cyclic', 'title': ('По кругу', 'Тегерек боюнча'),
     'rule': ('Только по кругу: A → B → C → A', 'Тегерек боюнча гана: A → B → C → A'),
     'color': '#e8590c', 'icon': 'fa-refresh', 'rods': 3, 'sizes': (2, 3, 4, 5)},
    {'key': 'four', 'title': ('Четыре стержня', 'Төрт таякча'),
     'rule': ('Собери башню на D', 'Мунараны D таякчасына чогулт'),
     'color': '#7048e8', 'icon': 'fa-th-large', 'rods': 4, 'sizes': (4, 5, 6, 7, 8)},
    {'key': 'shuffled', 'title': ('Перемешанная', 'Аралашкан'),
     'rule': ('Собери все диски на C', 'Бардык дисктерди C таякчасына чогулт'),
     'color': '#0c8599', 'icon': 'fa-random', 'rods': 3, 'sizes': (4, 5, 6, 7)},
    {'key': 'bicolor', 'title': ('Двухцветная', 'Эки түстүү'),
     'rule': ('Красные на B, синие на C. Равные можно класть друг на друга',
              'Кызылдар B, көктөр C таякчасына. Бирдей дисктерди бири-биринин үстүнө коюуга болот'),
     'color': '#c2255c', 'icon': 'fa-adjust', 'rods': 3, 'sizes': (2, 3, 4)},
)
BY_KEY = {item['key']: item for item in VARIANTS}

# The scattered starts of «Перемешанная», rods from the bottom up.
SHUFFLED = {
    4: [[2], [4], [3, 1]],
    5: [[3], [5, 4, 1], [2]],
    6: [[5], [6], [4, 3, 2, 1]],
    7: [[6, 4, 3], [7], [5, 2, 1]],
}

# Fewest moves of the two-colour tower, found by a full search (judge/test_hanoi.py checks them).
BICOLOR = {1: 2, 2: 8, 3: 23, 4: 53}


def tower(variant, n):
    """Everything on A, the biggest at the bottom; in the two-colour tower red (2k - 1) under blue (2k)."""
    rods = BY_KEY[variant]['rods']
    if variant == 'bicolor':
        bottom = [disk for k in range(n, 0, -1) for disk in (2 * k - 1, 2 * k)]
    else:
        bottom = list(range(n, 0, -1))
    return [bottom] + [[] for _ in range(rods - 1)]


def frame_stewart(n):
    best = [0]
    for k in range(1, n + 1):
        best.append(min(2 * best[m] + 2 ** (k - m) - 1 for m in range(k)))
    return best[n]


def cyclic(n):
    """Fewest moves of a tower to the rod two steps ahead when only A → B → C → A is allowed."""
    to_next, to_after = 0, 0
    for _ in range(n):
        to_next, to_after = 2 * to_after + 1, 2 * to_after + to_next + 2
    return to_after


def gather(start, target=2):
    """Fewest moves of a scattered start of three free rods to the tower on `target`."""
    where = {disk: index for index, rod in enumerate(start) for disk in rod}
    total = 0
    for k in range(len(where), 0, -1):
        if where[k] != target:
            total += 2 ** (k - 1)
            target = 3 - where[k] - target
    return total


def fewest(variant, n, start):
    if variant == 'classic':
        return 2 ** n - 1
    if variant == 'adjacent':
        return 3 ** n - 1
    if variant == 'cyclic':
        return cyclic(n)
    if variant == 'four':
        return frame_stewart(n)
    if variant == 'shuffled':
        return gather(start)
    return BICOLOR[n]


def make_levels():
    levels = []
    for item in VARIANTS:
        for n in item['sizes']:
            start = SHUFFLED[n] if item['key'] == 'shuffled' else tower(item['key'], n)
            levels.append({'id': '%s-%d' % (item['key'], n), 'variant': item['key'], 'n': n, 'rods': item['rods'],
                           'start': start, 'par': fewest(item['key'], n, start)})
    return levels


LEVELS = make_levels()
BY_ID = {item['id']: item for item in LEVELS}


def levels_of(variant):
    return [item for item in LEVELS if item['variant'] == variant]


def next_id(level_id):
    ids = [item['id'] for item in LEVELS]
    index = ids.index(level_id)
    return ids[index + 1] if index + 1 < len(ids) else None


def stars_for(moves, par):
    """3 for the fewest moves, 2 up to half as many again, 1 for any other solution (the same as core.js)."""
    if moves <= par:
        return 3
    return 2 if moves <= -(-par * 3 // 2) else 1
