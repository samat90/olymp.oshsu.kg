"""gen.py n m mode seed: mode 0 random roads, 1 star around one village, 2 one long cycle (all degrees equal),
3 no roads, 4 roads only between a few villages, 5 two hubs with equal degree (the larger number is built first)"""
import random
import sys

n, m, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 1009 + n * 17 + mode)
m = min(m, n * (n - 1) // 2)
edges = set()


def add(a, b):
    if a != b and (min(a, b), max(a, b)) not in edges:
        edges.add((min(a, b), max(a, b)))
        return True
    return False


def random_pairs(lo, hi, count):
    k = hi - lo + 1
    count = min(count, k * (k - 1) // 2 - len([e for e in edges if lo <= e[0] and e[1] <= hi]))
    if k * (k - 1) // 2 <= 3 * count + 10:
        pool = [(a, b) for a in range(lo, hi + 1) for b in range(a + 1, hi + 1) if (a, b) not in edges]
        for e in rnd.sample(pool, count):
            edges.add(e)
        return
    got = 0
    while got < count:
        if add(rnd.randint(lo, hi), rnd.randint(lo, hi)):
            got += 1


if mode == 0:
    random_pairs(1, n, m)
elif mode == 1:
    c = rnd.randint(1, n)
    others = [v for v in range(1, n + 1) if v != c]
    rnd.shuffle(others)
    for v in others[:m]:
        add(c, v)
elif mode == 2:
    if n >= 3:
        order = list(range(1, n + 1))
        rnd.shuffle(order)
        for i in range(n):
            add(order[i], order[(i + 1) % n])
    elif n == 2:
        add(1, 2)
elif mode == 4:
    k = max(2, min(n, int(m ** 0.5) * 2))
    random_pairs(1, k, m)
elif mode == 5:
    h1, h2 = sorted(rnd.sample(range(1, n + 1), 2))
    deg = min((n - 2) // 2, m // 2)
    rest = [v for v in range(1, n + 1) if v not in (h1, h2)]
    rnd.shuffle(rest)
    for v in rest[:deg]:
        add(h2, v)
    for v in rest[deg:2 * deg]:
        add(h1, v)
el = list(edges)
rnd.shuffle(el)
out = []
for a, b in el:
    if rnd.random() < 0.5:
        a, b = b, a
    out.append('%d %d' % (a, b))
print(n, len(out))
if out:
    print('\n'.join(out))
