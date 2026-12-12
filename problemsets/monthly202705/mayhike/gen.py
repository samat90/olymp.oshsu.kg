"""gen.py n m mode scale seed: mode 0 smooth hills (coarse random heights of the given scale, interpolated, small
noise), 1 flat land, 2 one long slope upwards, 3 maze of valleys (height 0) between walls (height 9),
4 completely random heights, 5 ridge across the map with one pass far away and bumpy detours,
6 smooth hills with the start or the finish closed by steep walls, 7 winding corridor whose height goes up
and down, 8 smooth hills where small differences dominate"""
import random
import sys

n, m, mode, scale, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 6151 + n * 37 + m * 41 + mode * 7 + scale)
scale = max(1, scale)


def smooth(amp, noise):
    cn, cm = n // scale + 2, m // scale + 2
    coarse = [[rnd.uniform(0, amp) for _ in range(cm)] for _ in range(cn)]
    h = [[0] * m for _ in range(n)]
    for i in range(n):
        a, fa = divmod(i, scale)
        fa /= scale
        for j in range(m):
            b, fb = divmod(j, scale)
            fb /= scale
            v = (coarse[a][b] * (1 - fa) * (1 - fb) + coarse[a + 1][b] * fa * (1 - fb) +
                 coarse[a][b + 1] * (1 - fa) * fb + coarse[a + 1][b + 1] * fa * fb)
            v += rnd.uniform(-noise, noise)
            h[i][j] = max(0, min(9, int(round(v))))
    return h


if mode == 0:
    h = smooth(9, 0.6)
elif mode == 1:
    c = rnd.randint(0, 9)
    h = [[c] * m for _ in range(n)]
elif mode == 2:
    k = max(1, (n + m) // 10)
    h = [[min(9, (i + j) // k) for j in range(m)] for i in range(n)]
elif mode == 3:
    h = [[9] * m for _ in range(n)]
    for i in range(0, n, 2):
        for j in range(m):
            h[i][j] = 0
        if i + 1 < n:
            h[i + 1][m - 1 if (i // 2) % 2 == 0 else 0] = 0
    if n % 2 == 0:  # the last row is a connector row: open it fully so that the finish lies on the snake
        h[n - 1] = [0] * m
    for _ in range(scale):
        i, j = rnd.randrange(n), rnd.randrange(m)
        if h[i][j] == 9:
            h[i][j] = 1 if rnd.random() < 0.5 else 8
elif mode == 4:
    h = [[rnd.randint(4, 4 + min(5, scale)) for _ in range(m)] for _ in range(n)]
elif mode == 5:
    h = [[rnd.choice([1, 1, 1, 2]) for _ in range(m)] for _ in range(n)]
    mid = n // 2
    pyramid = [2, 3, 4, 5, 6, 7, 8, 9, 8, 7, 6, 5, 4, 3, 2]
    for t, v in enumerate(pyramid):
        r = mid - len(pyramid) // 2 + t
        if 0 <= r < n:
            for j in range(m):
                h[r][j] = v
    gap = m - 1 - rnd.randint(0, max(0, m // 20))
    for t in range(len(pyramid)):
        r = mid - len(pyramid) // 2 + t
        if 0 <= r < n:
            h[r][gap] = 1 + t % 2
elif mode == 6:
    h = smooth(9, 0.5)
    ci, cj = (0, 0) if rnd.random() < 0.5 else (n - 1, m - 1)
    for a, b in ((ci + 1, cj), (ci - 1, cj), (ci, cj + 1), (ci, cj - 1)):
        if 0 <= a < n and 0 <= b < m:
            h[a][b] = h[ci][cj] + 2 if h[ci][cj] <= 7 else h[ci][cj] - 2
elif mode == 7:
    h = [[9] * m for _ in range(n)]
    path = []
    for i in range(0, n, 2):
        row = range(m) if (i // 2) % 2 == 0 else range(m - 1, -1, -1)
        path += [(i, j) for j in row]
        if i + 1 < n:
            path.append((i + 1, m - 1 if (i // 2) % 2 == 0 else 0))
    if n % 2 == 0 and path[-1][1] == 0:  # walk along the last row to the finish
        path += [(n - 1, j) for j in range(1, m)]
    cur = 0
    for i, j in path:
        h[i][j] = cur
        step = rnd.random()
        if step < 0.15:
            cur = min(7, cur + 1)
        elif step < 0.3:
            cur = max(0, cur - 1)
    for i in range(n):
        for j in range(m):
            if h[i][j] == 9 and rnd.random() < 0.02:
                h[i][j] = 8
else:
    h = smooth(4, 0.8)
print(n, m)
print('\n'.join(''.join(map(str, r)) for r in h))
