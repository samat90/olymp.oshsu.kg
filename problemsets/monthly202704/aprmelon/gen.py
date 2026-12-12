"""gen.py n q maxW mode seed: mode 0 random, 1 few distinct weights (many equal), 2 query ends hit exact weights,
3 empty answers (ranges between weights), 4 huge ranges covering almost all, 5 all weights equal, single-point queries"""
import random
import sys

n, q, W, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 7411 + mode * 31 + n + q)
if mode == 1:
    vals = [random.randint(1, W) for _ in range(random.randint(1, 5))]
    w = [random.choice(vals) for _ in range(n)]
elif mode == 3:
    w = [random.randint(1, max(1, W // 4)) * 4 for _ in range(n)]
elif mode == 5:
    v = random.randint(1, W)
    w = [v] * n
else:
    w = [random.randint(1, W) for _ in range(n)]
rows = []
for _ in range(q):
    if mode in (1, 2, 5):
        a, b = random.choice(w), random.choice(w)
        if random.random() < 0.3:
            b = a
        a, b = min(a, b), max(a, b)
        a = max(1, a + random.choice([0, 0, -1, 1]))
        b = max(a, min(10 ** 9, b + random.choice([0, 0, -1, 1])))
    elif mode == 3:
        if random.random() < 0.7:
            a = random.randint(0, max(0, W // 4)) * 4 + random.randint(1, 2)
            b = a + random.randint(0, 3 - (a % 4))
        else:
            a, b = sorted((random.randint(1, W), random.randint(1, W)))
    elif mode == 4:
        a, b = random.randint(1, 3), 10 ** 9 - random.randint(0, 3)
    else:
        a, b = sorted((random.randint(1, W), random.randint(1, W)))
    a = max(1, min(10 ** 9, a))
    b = max(a, min(10 ** 9, b))
    rows.append('%d %d' % (a, b))
print(n, q)
print(' '.join(map(str, w)))
print('\n'.join(rows))
