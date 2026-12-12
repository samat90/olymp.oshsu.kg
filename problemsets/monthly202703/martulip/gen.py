"""gen.py n m q maxV mode seed: mode 0 random rectangles and frame, 1 frame 1 x 1, 2 frame covers the whole field
(one position), 3 a thin strip field, 4 every planting covers the whole field (all frames equal),
5 small rectangles with the largest v (big sums), 6 huge overlapping rectangles with v = maxV and a big frame,
7 two equal plantings far apart (ties), 8 rectangles touching the bottom-right border"""
import random
import sys

n, m, q, V, mode, seed = (int(x) for x in sys.argv[1:7])
random.seed(seed * 8111 + n * 7 + m * 13 + mode)


def rnd_rect(maxh, maxw):
    h = random.randint(1, max(1, min(maxh, n)))
    w = random.randint(1, max(1, min(maxw, m)))
    r1 = random.randint(1, n - h + 1)
    c1 = random.randint(1, m - w + 1)
    return r1, c1, r1 + h - 1, c1 + w - 1


a = random.randint(1, n)
b = random.randint(1, m)
if mode == 1:
    a = b = 1
elif mode == 2:
    a, b = n, m
elif mode == 5:
    a = random.randint(1, max(1, n // 10))
    b = random.randint(1, max(1, m // 10))
elif mode == 7:
    a, b = max(1, n // 4), max(1, m // 4)
elif mode == 6:
    a = random.randint(n // 2 + 1, n) if n > 1 else 1
    b = random.randint(m // 2 + 1, m) if m > 1 else 1
rows = []
for k in range(q):
    if mode == 4:
        r = (1, 1, n, m)
    elif mode == 5:
        r = rnd_rect(max(1, n // 20), max(1, m // 20))
    elif mode == 6:
        r = rnd_rect(n, m)
        if random.random() < 0.5:
            r = (1, 1, n, m)
    elif mode == 7:
        if k < 2:
            h, w = max(1, n // 4), max(1, m // 4)
            r = (1, 1, h, w) if k == 0 else (n - h + 1, m - w + 1, n, m)
        else:  # small noise only in the middle, away from the two corner plantings
            h = random.randint(1, max(1, n // 50))
            w = random.randint(1, max(1, m // 50))
            r1 = random.randint(n // 4 + 1, max(n // 4 + 1, 3 * n // 4 - h + 1))
            c1 = random.randint(m // 4 + 1, max(m // 4 + 1, 3 * m // 4 - w + 1))
            r = (r1, c1, min(n, r1 + h - 1), min(m, c1 + w - 1))
    elif mode == 8:
        r1, c1, _, _ = rnd_rect(n, m)
        r = (r1, c1, n, m)
    else:
        r = rnd_rect(random.choice([n, max(1, n // 10)]), random.choice([m, max(1, m // 10)]))
    if mode == 7:
        v = V if k < 2 else 1
    elif mode in (5, 6):
        v = V
    else:
        v = random.randint(1, V)
    rows.append('%d %d %d %d %d' % (r + (v,)))
print(n, m, q, a, b)
print('\n'.join(rows))
