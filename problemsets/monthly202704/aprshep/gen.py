"""gen.py n m C mode seed: mode 0 (and 5) random points in [-C, C], 1 all shepherds left of all sheep,
2 sheep clustered around the shepherds, 3 shepherds stand on sheep points (many coincidences),
4 extreme coordinates: sheep near -C and C, shepherds mostly near -C, 6 sheep on both sides of every shepherd
(choice left-first or right-first matters), 7 shepherds in the middle, sheep spread to both ends,
8 evenly spaced shepherds, each with a near sheep on one side and a far one on the other (mirrored for odd seeds)"""
import random
import sys

n, m, C, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 8467 + mode * 37 + n + m)


def r(lo=-C, hi=C):
    return random.randint(max(-C, lo), min(C, hi))


if mode == 1:
    cut = r(-C // 2, C // 2)
    p = [r(-C, cut) for _ in range(n)]
    s = [r(cut, C) for _ in range(m)]
elif mode == 2:
    p = [r() for _ in range(n)]
    spread = max(1, C // max(1, n) * 2)
    s = [max(-C, min(C, random.choice(p) + random.randint(-spread, spread))) for _ in range(m)]
elif mode == 3:
    s = [r() for _ in range(m)]
    p = [random.choice(s) if random.random() < 0.7 else r() for _ in range(n)]
elif mode == 4:
    p = [-C + random.randint(0, 5) if random.random() < 0.8 else C - random.randint(0, 3 * C // 2) for _ in range(n)]
    s = [random.choice([-C, C]) + random.randint(-5, 5) for _ in range(m)]
    p = [max(-C, min(C, x)) for x in p]
    s = [max(-C, min(C, x)) for x in s]
elif mode == 6:
    p = sorted(r() for _ in range(n))
    s = []
    for _ in range(m):
        i = random.randrange(n)
        lo = p[i - 1] if i > 0 else -C
        hi = p[i + 1] if i + 1 < n else C
        side = random.random()
        if side < 0.5:
            s.append(r(p[i] - (p[i] - lo) // random.choice([1, 8, 50]), p[i]))
        else:
            s.append(r(p[i], hi))
    random.shuffle(p)
elif mode == 7:
    p = [r(-C // 100, C // 100) for _ in range(n)]
    s = [r() for _ in range(m)]
    s[0], s[-1] = -C, C
elif mode == 8:
    G = max(4, 2 * C // n)
    p = [-C + i * G + G // 2 for i in range(n)]
    left = [random.randint(0, G // 6) for _ in range(n)]
    right = [random.randint(G // 4, G // 2 - 1) for _ in range(n)]
    s = []
    for i in range(n):
        if len(s) + 2 <= m:
            s += [p[i] - left[i], p[i] + right[i]]
    while len(s) < m:
        i = random.randrange(n)
        s.append(random.randint(p[i] - left[i], p[i] + right[i]))
    s = [max(-C, min(C, x)) for x in s]
    if seed % 2:
        p = [-x for x in p]
        s = [-x for x in s]
else:
    p = [r() for _ in range(n)]
    s = [r() for _ in range(m)]
random.shuffle(s)
print(n, m)
print(' '.join(map(str, p)))
print(' '.join(map(str, s)))
