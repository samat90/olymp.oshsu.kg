"""gen.py n mode maxp maxw seed: mode 0 random tree, 1 one long path, 2 star, 3 caterpillar (path with leaves),
4 balanced-like tree (parent near i/2), 5 path with heavy villages at both ends, 6 nobody lives anywhere,
7 everybody lives in one village, 8 broom (long path ending in a star), 9 random tree with equal families and
equal roads (many ties)"""
import random
import sys

n, mode, maxp, maxw, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 3571 + n * 29 + mode * 101 + maxp)
par = [0] * n
for i in range(1, n):
    if mode in (1, 5):
        par[i] = i - 1
    elif mode == 2:
        par[i] = 0
    elif mode == 3:
        spine = max(1, n // 3)
        par[i] = i - 1 if i < spine else rnd.randint(0, spine - 1)
    elif mode == 4:
        par[i] = rnd.randint(max(0, i // 2 - 1), max(0, (i - 1) // 2))
    elif mode == 8:
        handle = max(1, n // 2)
        par[i] = i - 1 if i < handle else handle - 1
    else:
        par[i] = rnd.randint(max(0, i - rnd.choice([3, 100, n])), i - 1)
p = [rnd.randint(0, maxp) for _ in range(n)]
if mode == 5:
    p = [rnd.randint(0, max(0, maxp // 50)) for _ in range(n)]
    for i in range(min(n, 5)):
        p[i] = maxp
        p[n - 1 - i] = maxp
elif mode == 6:
    p = [0] * n
elif mode == 7:
    p = [0] * n
    p[rnd.randint(0, n - 1)] = maxp
elif mode == 9:
    p = [maxp] * n
w = [rnd.randint(1, maxw) for _ in range(n)]
if mode == 9:
    w = [maxw] * n
perm = list(range(1, n + 1))
rnd.shuffle(perm)
pp = [0] * (n + 1)
for i in range(n):
    pp[perm[i]] = p[i]
rows = []
for i in range(1, n):
    a, b = perm[i], perm[par[i]]
    if rnd.random() < 0.5:
        a, b = b, a
    rows.append('%d %d %d' % (a, b, w[i]))
rnd.shuffle(rows)
print(n)
print(' '.join(map(str, pp[1:])))
if rows:
    print('\n'.join(rows))
