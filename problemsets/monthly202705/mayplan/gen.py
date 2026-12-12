"""gen.py n m mode seed: mode 0 random rules without contradictions, 1 as mode 0 plus one long cycle,
2 one long chain, 3 no rules, 4 subjects in layers with rules between neighbouring layers, 5 few rules repeated
many times, 6 as mode 0 plus a pair of opposite rules, 7 chain with many shortcuts (the shortest way is not
the answer), 8 wide graph: many subjects depend on a few"""
import random
import sys

n, m, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 9241 + n * 7 + m * 19 + mode)
perm = list(range(1, n + 1))
rnd.shuffle(perm)
rules = []


def forward(cnt, span=None):
    res = []
    for _ in range(cnt):
        a = rnd.randint(0, n - 2)
        hi = n - 1 if span is None else min(n - 1, a + span)
        res.append((a, rnd.randint(a + 1, hi)))
    return res


if n >= 2:
    if mode in (0, 1, 6):
        rules = forward(m, rnd.choice([None, 5, 50, 1000]))
        if mode == 1:
            length = min(n, rnd.choice([2, 3, 10, max(2, n // 2)]))
            start = rnd.randint(0, n - length)
            rules += [(i, i + 1) for i in range(start, start + length - 1)] + [(start + length - 1, start)]
        if mode == 6:
            a, b = rnd.choice(rules) if rules else (0, 1)
            rules.append((b, a))
    elif mode == 2:
        rules = [(i, i + 1) for i in range(n - 1)]
    elif mode == 4:
        layers = max(2, min(n, rnd.choice([3, 10, 100, 1000])))
        cut = sorted(rnd.sample(range(1, n), min(n - 1, layers - 1)))
        bounds = [0] + cut + [n]
        for _ in range(m):
            t = rnd.randint(0, len(bounds) - 3)
            a = rnd.randint(bounds[t], bounds[t + 1] - 1)
            b = rnd.randint(bounds[t + 1], bounds[t + 2] - 1)
            rules.append((a, b))
        for t in range(len(bounds) - 2):  # keep every layer in its own semester
            for b in range(bounds[t + 1], bounds[t + 2]):
                rules.append((rnd.randint(bounds[t], bounds[t + 1] - 1), b))
    elif mode == 5:
        base = forward(max(1, m // 20))
        rules = [rnd.choice(base) for _ in range(m)]
    elif mode == 7:
        rules = [(i, i + 1) for i in range(n - 1)]
        rules += forward(max(0, m - len(rules)))
    elif mode == 8:
        heads = max(1, min(n - 1, 5))
        for b in range(heads, n):
            rules.append((rnd.randint(0, heads - 1), b))
        rules += forward(max(0, m - len(rules)), 3)
rules = rules[:200000]
rnd.shuffle(rules)
out = ['%d %d' % (n, len(rules))]
out += ['%d %d' % (perm[a], perm[b]) for a, b in rules]
print('\n'.join(out))
