"""gen.py T maxN maxK maxM mode seed: mode 0 random, 1 n and k share a big divisor, 2 k is a multiple of n,
3 m is a multiple of the cycle, 4 cycle a little longer than m, 5 n = 1 or k = 1"""
import random
import sys
from math import gcd

T, N, K, M, mode, seed = (int(x) for x in sys.argv[1:7])
random.seed(seed * 4421 + mode * 7 + N % 1000)
rows = []
for i in range(T):
    n = random.randint(1, N) if i else N
    k = random.randint(1, K)
    m = random.randint(1, M)
    if mode == 1:
        g = random.randint(2, max(2, min(n, 10 ** 6)))
        n = max(g, n - n % g)
        k = g * random.randint(1, max(1, K // g))
    elif mode == 2:
        n = random.randint(1, max(1, K // 10 ** 3))
        k = n * random.randint(1, max(1, K // n))
    elif mode == 3:
        L = n // gcd(n, k)
        m = L * random.randint(1, max(1, M // L))
    elif mode == 4:
        L = n // gcd(n, k)
        m = max(1, min(M, L - random.randint(0, 3)))
    elif mode == 5:
        if i % 2:
            n = 1
        else:
            k = 1
    rows.append('%d %d %d' % (n, k, m))
print(T)
print('\n'.join(rows))
