"""gen.py n mode seed: mode 0 random, 1 everybody solved the same number (penalty decides), 2 the same number and
the same penalty (names decide), 3 names that are prefixes of each other with equal results, 4 rows already in the
answer order, 5 rows in reverse answer order, 6 few distinct results (big groups of ties), 7 extreme values"""
import random
import string
import sys

n, mode, seed = (int(x) for x in sys.argv[1:4])
random.seed(seed * 6007 + n * 13 + mode)
names = set()


def new_name(base=''):
    while True:
        if mode == 3:
            root = random.choice(['ali', 'aiba', 'nur', 'aza', 'bek', 'ai'])
            name = root + ''.join(random.choice('abekn') for _ in range(random.randint(0, 7 - len(root) + 3)))
            name = name[:10]
        else:
            name = ''.join(random.choice(string.ascii_lowercase) for _ in range(random.randint(1, 10)))
        if name not in names:
            names.add(name)
            return name


rows = []
fixed_solved = random.randint(0, 7)
fixed_pen = random.randint(0, 10000)
for i in range(n):
    name = new_name()
    if mode == 1:
        s, p = fixed_solved, random.randint(0, 10000)
    elif mode in (2, 3):
        s, p = fixed_solved, fixed_pen
    elif mode == 6:
        s, p = random.randint(5, 6), random.choice([100, 250, 400])
    elif mode == 7:
        s, p = random.choice([0, 7]), random.choice([0, 10000])
    else:
        s = random.randint(0, 7)
        p = 0 if s == 0 and random.random() < 0.5 else random.randint(0, 10000)
    rows.append((name, s, p))
if mode in (4, 5):
    rows.sort(key=lambda r: (-r[1], r[2], r[0]), reverse=(mode == 5))
print(n)
print('\n'.join('%s %d %d' % r for r in rows))
