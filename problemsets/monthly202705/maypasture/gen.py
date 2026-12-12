"""gen.py n m mode percent seed: mode 0 random grass with the given percent, 1 all grass, 2 no grass,
3 chessboard (only single cells), 4 one long snake through the whole map, 5 stripes with rare bridges,
6 random rectangles of grass, 7 diagonal lines (touch only by corners)"""
import random
import sys

n, m, mode, pct, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 4241 + n * 7 + m * 13 + mode)
g = [['.'] * m for _ in range(n)]
if mode == 0:
    for i in range(n):
        for j in range(m):
            if rnd.randint(1, 100) <= pct:
                g[i][j] = '#'
elif mode == 1:
    g = [['#'] * m for _ in range(n)]
elif mode == 3:
    for i in range(n):
        for j in range(m):
            if (i + j) % 2 == 0:
                g[i][j] = '#'
elif mode == 4:
    for i in range(0, n, 2):
        for j in range(m):
            g[i][j] = '#'
        if i + 1 < n:
            g[i + 1][m - 1 if (i // 2) % 2 == 0 else 0] = '#'
elif mode == 5:
    for i in range(0, n, 2):
        for j in range(m):
            g[i][j] = '#'
        if i + 1 < n and rnd.randint(1, 100) <= pct:
            g[i + 1][rnd.randint(0, m - 1)] = '#'
elif mode == 6:
    for _ in range(max(1, pct)):
        a, b = sorted(rnd.randint(0, n - 1) for _ in range(2))
        c, e = sorted(rnd.randint(0, m - 1) for _ in range(2))
        b = min(b, a + max(1, n // 6))
        e = min(e, c + max(1, m // 6))
        for i in range(a, b + 1):
            for j in range(c, e + 1):
                g[i][j] = '#'
elif mode == 7:
    for i in range(n):
        for j in range(m):
            if (i + j) % 3 == 0:
                g[i][j] = '#'
print(n, m)
print('\n'.join(''.join(r) for r in g))
