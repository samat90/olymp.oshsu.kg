"""gen.py n top mode seed: mode 0 random times 0..top, 1 points on a map (symmetric times), 2 one cheap cycle hidden
among expensive times, 3 times where going around through another pasture is shorter than the direct way,
4 the cheap cycle runs only one way, 5 all times equal, 6 a few pastures far from the others"""
import random
import sys

n, top, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 8761 + n * 97 + top % 100003 + mode)
d = [[0] * n for _ in range(n)]
if mode == 1:
    pts = [(rnd.randint(0, top // 2), rnd.randint(0, top // 2)) for _ in range(n)]
    for i in range(n):
        for j in range(n):
            d[i][j] = abs(pts[i][0] - pts[j][0]) + abs(pts[i][1] - pts[j][1])
else:
    for i in range(n):
        for j in range(n):
            if i != j:
                d[i][j] = rnd.randint(0, top)
    if mode in (2, 4):
        order = list(range(n))
        rnd.shuffle(order)
        for i in range(n):
            for j in range(n):
                if i != j:
                    d[i][j] = rnd.randint(top // 2, top)
        for a, b in zip(order, order[1:] + order[:1]):
            if a != b:
                d[a][b] = rnd.randint(0, max(0, top // 100))
                if mode == 2:
                    d[b][a] = d[a][b]
    elif mode == 3:
        hub = rnd.randrange(n)
        for i in range(n):
            for j in range(n):
                if i != j:
                    d[i][j] = rnd.randint(top // 2, top)
        for i in range(n):
            if i != hub:
                d[i][hub] = rnd.randint(0, max(0, top // 20))
                d[hub][i] = rnd.randint(0, max(0, top // 20))
    elif mode == 5:
        for i in range(n):
            for j in range(n):
                if i != j:
                    d[i][j] = top
    elif mode == 6:
        far = set(rnd.sample(range(n), min(n, 3)))
        for i in range(n):
            for j in range(n):
                if i != j:
                    d[i][j] = rnd.randint(0, max(0, top // 100))
                    if (i in far) != (j in far):
                        d[i][j] = rnd.randint(top // 2, top)
print(n)
print('\n'.join(' '.join(map(str, row)) for row in d))
