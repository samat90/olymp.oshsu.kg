"""gen.py m L maxW mode seed: mode 0 random, 1 short garlands, 2 every garland covers the whole embankment,
3 nested garlands, 4 many garlands share the same ends, 5 k is exactly the maximum, 6 k above the maximum,
7 garlands touching end to end (r + 1 = next l) and k = 1"""
import random
import sys

m, L, W, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 3301 + m * 17 + mode)
segs = []
for i in range(m):
    if mode == 1:
        l = random.randint(1, L)
        r = min(L, l + random.randint(0, 10))
    elif mode == 2:
        l, r = 1, L
    elif mode == 3:
        c = L // 2 + 1
        h = random.randint(0, L // 2)
        l, r = max(1, c - h), min(L, c + h)
    elif mode == 4:
        pts = [1, max(1, L // 3), max(1, L // 2), L]
        a, b = random.choice(pts), random.choice(pts)
        l, r = min(a, b), max(a, b)
    elif mode == 7:
        step = max(1, L // m)
        l = min(L, 1 + i * step)
        r = min(L, l + step - 1) if i < m - 1 else L
    else:
        a, b = random.randint(1, L), random.randint(1, L)
        l, r = min(a, b), max(a, b)
    segs.append((l, r, random.randint(1, W)))


def maximum():
    ev = {}
    for l, r, w in segs:
        ev[l] = ev.get(l, 0) + w
        ev[r + 1] = ev.get(r + 1, 0) - w
    cur = best = 0
    for p in sorted(ev):
        cur += ev[p]
        if p <= L:
            best = max(best, cur)
    return best


if mode == 5:
    k = maximum()
elif mode == 6:
    k = maximum() + 1
elif mode == 7:
    k = 1
else:
    k = random.randint(1, max(1, maximum()))
print(m, L, k)
print('\n'.join('%d %d %d' % s for s in segs))
