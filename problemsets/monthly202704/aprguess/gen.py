"""gen.py T maxN mode seed: mode 0 random, 1 x at the ends (1 or n), 2 n is a power of two or one less,
3 x is the very first middle or next to it, 4 n = maxN for every game, 5 x is the deepest number (n = 2^k)"""
import random
import sys

T, N, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 9173 + mode * 13 + N % 1009)
rows = []
for i in range(T):
    n = random.randint(1, N) if i else N
    if mode == 0:
        x = random.randint(1, n)
    elif mode == 1:
        x = random.choice([1, n, min(n, 2), max(1, n - 1)])
    elif mode == 2:
        k = random.randint(0, max(0, N.bit_length() - 1))
        n = max(1, min(N, (1 << k) - random.randint(0, 1)))
        x = random.randint(1, n)
    elif mode == 3:
        m = (1 + n) // 2
        x = max(1, min(n, m + random.randint(-2, 2)))
    elif mode == 4:
        n = N
        x = random.randint(1, n)
    else:
        k = random.randint(0, max(0, N.bit_length() - 1))
        n = max(1, min(N, 1 << k))
        x = n if random.random() < 0.7 else random.randint(1, n)
    rows.append('%d %d' % (n, x))
print(T)
print('\n'.join(rows))
