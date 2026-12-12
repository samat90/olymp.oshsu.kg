"""gen.py n m maxK mode seed: mode 0 random arrows, 1 mostly one direction (long cycles along rows or columns),
2 diagonal staircase (each row goes right and steps down at a shifting column: very long cycles),
3 snake through the whole field ending in a cycle of length 2 (very long tail), 4 random arrows with k chosen
right around the length of the tail and of the tail plus the cycle, 5 snake ending in a cycle along its last row, k near the end,
6 staircase with k near the tail plus the cycle, 7 random with k = 0 or tiny"""
import random
import sys

n, m, K, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 6151 + mode * 31 + n * 7 + m)
step = {'U': (-1, 0), 'D': (1, 0), 'L': (0, -1), 'R': (0, 1)}
g = [[random.choice('UDLR') for _ in range(m)] for _ in range(n)]
r, c = random.randint(1, n), random.randint(1, m)
if mode == 1:
    main = random.choice('UDLR')
    g = [[main if random.random() < 0.97 else random.choice('UDLR') for _ in range(m)] for _ in range(n)]
elif mode in (2, 6):
    shift = random.randint(0, m - 1)
    g = [['R'] * m for _ in range(n)]
    for i in range(n):
        g[i][(shift - i) % m] = 'D'
elif mode in (3, 5):
    g = [['R' if i % 2 == 0 else 'L'] * m for i in range(n)]
    for i in range(n - 1):
        g[i][m - 1 if i % 2 == 0 else 0] = 'D'
    last = n - 1
    if mode == 3:
        # the last row runs into a pair of cells pointing at each other
        if m >= 2:
            end = m - 1 if last % 2 == 0 else 0
            g[last][end] = 'L' if last % 2 == 0 else 'R'
        else:
            g[last][0] = 'U' if n >= 2 else 'R'
    else:
        # the last row is a loop of its own
        if last % 2 == 0:
            g[last][m - 1] = 'R'  # wraps to column 1, then goes right again: the whole last row is a cycle
        else:
            g[last][0] = 'L'
        if random.random() < 0.5 and n >= 2:
            g[last][random.randint(0, m - 1)] = 'U'
    r, c = 1, 1


def walk(r, c):
    seen, order = {}, []
    while (r, c) not in seen:
        seen[(r, c)] = len(order)
        order.append((r, c))
        dr, dc = step[g[r - 1][c - 1]]
        r, c = (r - 1 + dr) % n + 1, (c - 1 + dc) % m + 1
    mu = seen[(r, c)]
    return mu, len(order) - mu


k = random.randint(0, K)
if mode in (4, 5, 6):
    mu, lam = walk(r, c)
    base = random.choice([mu, mu + lam, mu + lam - 1, mu - 1, mu + 2 * lam, mu + lam + 1])
    k = max(0, min(K, base + random.randint(-2, 2)))
elif mode == 7:
    k = random.choice([0, 1, 2])
if random.random() < 0.15 and mode not in (4, 5, 6, 7):
    k = K
print(n, m)
print('\n'.join(''.join(row) for row in g))
print(r, c, k)
