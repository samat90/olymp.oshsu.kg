"""gen.py T maxN maxAB mode seed: mode 0 random, 1 a and b share a big factor, 2 a = b or a divides b,
3 coprime big a and b (lcm overflows 64 bits), 4 a or b bigger than n, 5 a = 1 or b = 1"""
import random
import sys
from math import gcd

T, N, M, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 1009 + mode)
rows = []
for i in range(T):
    n = N if i == 0 else random.randint(max(1, N // 2), N)
    if mode == 0:
        a, b = random.randint(1, M), random.randint(1, M)
    elif mode == 1:
        g = random.randint(1, max(1, int(M ** 0.5)))
        a, b = g * random.randint(1, max(1, M // g // 1000 or 1)), g * random.randint(1, max(1, M // g // 1000 or 1))
    elif mode == 2:
        a = random.randint(1, max(1, M // 1000))
        b = a if random.random() < 0.5 else a * random.randint(1, 1000)
    elif mode == 3:
        a = random.randint(max(1, int(M ** 0.5)), M)
        b = random.randint(max(1, int(M ** 0.5)), M)
        while gcd(a, b) != 1:
            b -= 1 if b > 1 else -1
    elif mode == 4:
        a, b = random.randint(1, max(1, n // 10 ** 6)), n + random.randint(1, 10)
        if i % 2:
            a, b = b, a
    else:
        a, b = 1, random.randint(1, M)
        if i % 2:
            a, b = b, a
    rows.append('%d %d %d' % (n, min(a, 10 ** 18), min(b, 10 ** 18)))
print(T)
print('\n'.join(rows))
