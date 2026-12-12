"""gen.py T maxA maxN maxM mode seed: mode 0 random, 1 a - 1 shares factors with m (a = 1 + multiple of a divisor
of m, a = 1, a multiple of m), 2 m is a power of two or of a small prime (no modular inverse), 3 m = 1, m = 2,
m prime near the limit and other small m, 4 the largest a, n, m and their neighbours, 5 n = 1, 2 and powers of 2"""
import random
import sys

T, A, N, M, mode, seed = (int(x) for x in sys.argv[1:7])
random.seed(seed * 2909 + mode * 37 + M % 1021)
rows = []
for i in range(T):
    a, n, m = random.randint(1, A), random.randint(1, N), random.randint(1, M)
    if mode == 1:
        g = random.choice([2, 3, 4, 6, 8, 12, 30, 64, 210, 1024, random.randint(2, 10 ** 6)])
        g = min(g, M)
        m = g * random.randint(1, max(1, M // g))  # a - 1 below shares the divisor g with m
        kind = random.random()
        if kind < 0.6:
            a = 1 + g * random.randint(0, max(0, (A - 1) // g))
        elif kind < 0.8:
            a = 1
        else:
            a = m * random.randint(1, max(1, A // m)) if m <= A else a
        a = max(1, min(A, a))
    elif mode == 2:
        p = random.choice([2, 2, 3, 5, 7, 10])
        m = 1
        while m * p <= M and random.random() < 0.97:
            m *= p
        if random.random() < 0.5:
            a = 1 + p * random.randint(0, max(0, (A - 1) // p))
            a = max(1, min(A, a))
    elif mode == 3:
        m = random.choice([1, 2, 3, 4, 6, 12, 1000000007, 998244353, M, M - 1, (1 << 61) - 1 if M >= (1 << 61) else M])
        m = max(1, min(M, m))
    elif mode == 4:
        a = A - random.randint(0, 3)
        n = N - random.randint(0, 3)
        m = M - random.randint(0, 3)
        if random.random() < 0.3:
            a = m + 1 if m + 1 <= A else a
    elif mode == 5:
        n = random.choice([1, 2, 3, 1 << random.randint(0, 59), (1 << random.randint(1, 59)) - 1, N])
        n = max(1, min(N, n))
    rows.append('%d %d %d' % (a, n, m))
print(T)
print('\n'.join(rows))
