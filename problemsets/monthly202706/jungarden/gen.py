"""gen.py n m wall mode seed: wall is the percent of cells with an obstacle. A random path from the start to the
end is kept free, except in mode 6. Mode 0 random apples, 1 a few rich cells far apart, 2 a full wall across the
garden with one gap, 3 apples only on a winding corridor, 4 all apples equal, 5 a snake of obstacles that leaves one
long way, 6 a full wall across the garden: there is no way"""
import random
import sys

n, m, wall, mode, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 3571 + n * 1009 + m * 7 + wall * 31 + mode)
if mode == 1:
    a = [[rnd.randint(0, 10) for _ in range(m)] for _ in range(n)]
    for _ in range(max(1, n * m // 2000)):
        a[rnd.randrange(n)][rnd.randrange(m)] = 1000
elif mode == 3:
    a = [[rnd.randint(0, 3) for _ in range(m)] for _ in range(n)]
elif mode == 4:
    a = [[7] * m for _ in range(n)]
else:
    a = [[rnd.randint(0, 1000) for _ in range(m)] for _ in range(n)]
for i in range(n):
    for j in range(m):
        if rnd.randint(1, 100) <= wall:
            a[i][j] = -1


def monotone_path(stops):
    """Cells of a random right/down path through the given cells (each one right of and below the one before)."""
    cells = []
    for (i, j), (ti, tj) in zip(stops, stops[1:]):
        while (i, j) != (ti, tj):
            cells.append((i, j))
            if i == ti or (j < tj and rnd.random() < (tj - j) / (tj - j + ti - i)):
                j += 1
            else:
                i += 1
    cells.append(stops[-1])
    return cells


stops = [(0, 0), (n - 1, m - 1)]
if mode in (2, 6) and n + m > 3:
    # Every right/down path visits exactly one cell with i + j = k: blocking all of them cuts the garden.
    k = rnd.randint(1, n + m - 3)
    line = [(i, k - i) for i in range(max(0, k - m + 1), min(n - 1, k) + 1)]
    for i, j in line:
        a[i][j] = -1
    if mode == 2:
        stops = [(0, 0), rnd.choice(line), (n - 1, m - 1)]
if mode == 3:
    for i, j in monotone_path(stops):
        a[i][j] = 1000
elif mode == 5:
    for i in range(1, n - 1, 2):
        hole = m - 1 if (i // 2) % 2 == 0 else 0
        for j in range(m):
            if j != hole:
                a[i][j] = -1
elif mode != 6:
    for i, j in monotone_path(stops):
        if a[i][j] < 0:
            a[i][j] = rnd.randint(0, 1000)
a[0][0] = max(a[0][0], 0)
a[n - 1][m - 1] = max(a[n - 1][m - 1], 0)
print(n, m)
print('\n'.join(' '.join(map(str, row)) for row in a))
