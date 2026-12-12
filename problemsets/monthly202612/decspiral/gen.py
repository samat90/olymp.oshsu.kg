"""gen.py q maxC mode seed: mode 0 random cells and numbers, 1 corners of the rings, 2 numbers next to odd
squares, 3 cells on the axes and diagonals, 4 the farthest cells and the largest numbers, 5 mixed with v = 1"""
import random
import sys

q, C, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 6007 + mode * 19 + C % 983)
V = min(4 * 10 ** 18, (2 * C + 1) ** 2)
rows = []
for i in range(q):
    k = random.randint(0, C)
    if random.random() < 0.5:
        if mode == 1:
            x, y = random.choice([(k, k), (-k, k), (-k, -k), (k, -k), (k, -k + 1), (k - 1, -k)])
        elif mode == 3:
            x, y = random.choice([(k, 0), (0, k), (-k, 0), (0, -k), (k, k), (-k, -k)])
        elif mode == 4:
            x, y = random.choice([(C, C), (-C, C), (-C, -C), (C, -C), (C, random.randint(-C, C))])
        else:
            x, y = random.randint(-C, C), random.randint(-C, C)
        x, y = max(-C, min(C, x)), max(-C, min(C, y))
        rows.append('1 %d %d' % (x, y))
    else:
        if mode in (1, 2):
            s = 2 * random.randint(0, C) + 1
            v = s * s + random.randint(-1, 1)
        elif mode == 4:
            v = V - random.randint(0, 10)
        elif mode == 5 and i % 10 == 0:
            v = 1
        else:
            v = random.randint(1, V)
        rows.append('2 %d' % max(1, min(V, v)))
print(q)
print('\n'.join(rows))
