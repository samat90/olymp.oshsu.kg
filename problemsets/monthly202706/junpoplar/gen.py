"""gen.py n top mode seed: mode 0 random 1..top, 1 increasing with noise, 2 decreasing with noise, 3 several
increasing runs one after another, 4 strictly increasing, 5 equal heights in long increasing steps (strictness
matters), 6 zigzag, 7 the answer hidden among random big values"""
import random
import sys

n, top, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 2713 + n * 19 + top % 999983 + mode)
if mode == 0:
    h = [rnd.randint(1, top) for _ in range(n)]
elif mode == 1:
    h = [max(1, min(top, i * (top // n + 1) + rnd.randint(-top // 50, top // 50))) for i in range(n)]
elif mode == 2:
    h = [max(1, min(top, top - i * (top // n) + rnd.randint(-top // 50, top // 50))) for i in range(n)]
elif mode == 3:
    runs = rnd.randint(2, 50)
    h = []
    for r in range(runs):
        length = n // runs + (1 if r < n % runs else 0)
        base = rnd.randint(1, top // 2)
        h += [min(top, base + k * rnd.randint(1, 3)) for k in range(length)]
elif mode == 4:
    if top >= n:
        h = sorted(rnd.sample(range(1, top + 1), n))
    else:
        h = list(range(1, n + 1))
elif mode == 5:
    h = []
    value = 1
    while len(h) < n:
        h += [value] * rnd.randint(1, 30)
        value += 1
    h = h[:n]
elif mode == 6:
    h = [rnd.randint(top // 2, top) if i % 2 == 0 else rnd.randint(1, top // 2) for i in range(n)]
else:
    h = [rnd.randint(top // 2, top) for _ in range(n)]
    hidden = sorted(rnd.sample(range(1, top // 2), min(n // 3, 1000)))
    places = sorted(rnd.sample(range(n), len(hidden)))
    for p, v in zip(places, hidden):
        h[p] = v
print(n)
print(' '.join(map(str, h)))
