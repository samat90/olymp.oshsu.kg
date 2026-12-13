"""gen.py n top mode seed: mode 0 random 0..top, 1 one huge price among small ones, 2 prices that make the greedy
"take every other stall" wrong, 3 all prices equal, 4 increasing, 5 many zeros, 6 pairs of neighbours where the
second is a little bigger"""
import random
import sys

n, top, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 6151 + n * 17 + top % 1000003 + mode)
if mode == 0:
    a = [rnd.randint(0, top) for _ in range(n)]
elif mode == 1:
    a = [rnd.randint(0, max(0, top // 1000)) for _ in range(n)]
    for _ in range(max(1, n // 1000)):
        a[rnd.randrange(n)] = top
elif mode == 2:
    a = []
    while len(a) < n:
        x = rnd.randint(top // 2, top)
        a += [x, rnd.randint(0, top // 4), rnd.randint(0, top // 4), x]
    a = a[:n]
elif mode == 3:
    a = [top] * n
elif mode == 4:
    a = sorted(rnd.randint(0, top) for _ in range(n))
elif mode == 5:
    a = [rnd.randint(0, top) if rnd.random() < 0.1 else 0 for _ in range(n)]
else:
    a = []
    while len(a) < n:
        x = rnd.randint(0, max(0, top - 2))
        a += [x, x + rnd.randint(1, 2)]
    a = a[:n]
print(n)
print(' '.join(map(str, a)))
