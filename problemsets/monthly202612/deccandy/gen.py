"""gen.py T maxN mode seed: mode 0 random, 1 perfect squares and their neighbours, 2 highly composite numbers
near maxN, 3 the largest n and its neighbours"""
import random
import sys

T, N, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 3301 + mode * 13 + N % 991)
rows = []
for i in range(T):
    if mode == 0:
        n = random.randint(1, N) if i else N
    elif mode == 1:
        r = random.randint(1, int(N ** 0.5))
        n = min(N, max(1, r * r + random.randint(-1, 1)))
    elif mode == 2:
        n = 1
        for p in (2, 2, 2, 3, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
            if n * p <= N and random.random() < 0.8:
                n *= p
        n = max(1, n * (N // n) if random.random() < 0.5 else n)
    else:
        n = N - random.randint(0, 5)
    rows.append(str(n))
print(T)
print('\n'.join(rows))
