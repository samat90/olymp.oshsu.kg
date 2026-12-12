"""gen.py n spread mode seed: mode 0 random around zero, 1 all frost, 2 no frost, 3 alternating,
4 one long frost in the middle, 5 long frost at both ends, 6 frost runs of growing length"""
import random
import sys

n, spread, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 7919 + n * 31 + mode)
if mode == 0:
    shift = random.randint(-spread // 2, spread // 2) if spread > 1 else 0
    t = [max(-50, min(50, random.randint(-spread, spread) + shift)) for _ in range(n)]
elif mode == 1:
    t = [random.randint(-50, -1) for _ in range(n)]
elif mode == 2:
    t = [random.randint(0, 50) for _ in range(n)]
elif mode == 3:
    t = [(-1 - random.randint(0, 49)) if i % 2 == 0 else random.randint(0, 50) for i in range(n)]
elif mode == 4:
    t = [random.randint(0, 50) for _ in range(n)]
    a = n // 4
    for i in range(a, n - a):
        t[i] = random.randint(-50, -1)
elif mode == 5:
    t = [random.randint(-50, -1) for _ in range(n)]
    t[n // 2] = 0
else:
    t, length = [], 1
    while len(t) < n:
        t += [random.randint(-50, -1)] * length + [random.randint(0, 50)]
        length += 1
    t = t[:n]
print(n)
print(' '.join(map(str, t)))
