"""gen.py n maxA mode seed: mode 0 random weights and a random window, 1 window hits exact pair sums,
2 all weights equal or nearly, 3 the window takes almost every pair (L = 1, big R), 4 empty window,
5 the largest values (sums above 2^31), 6 window of width one around a frequent sum"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 5309 + mode * 17 + n)
if mode == 2:
    v = random.randint(1, A)
    a = [max(1, min(A, v + random.randint(0, 1))) for _ in range(n)]
elif mode == 5:
    a = [10 ** 9 - random.randint(0, 10 ** 6) for _ in range(n)]
else:
    a = [random.randint(1, A) for _ in range(n)]


def pair_sum():
    if n == 1:
        return 2 * a[0]
    i, j = random.sample(range(n), 2)
    return a[i] + a[j]


if mode == 1 or mode == 6:
    L, R = sorted((pair_sum(), pair_sum()))
    if mode == 6:
        R = L
elif mode == 2:
    L = 2 * min(a)
    R = L + random.randint(0, 1)
elif mode == 3:
    L, R = 1, 2 * 10 ** 9 - random.randint(0, 2)
elif mode == 4:
    if random.random() < 0.5:
        L, R = 1, max(1, 2 * min(a) - 1)
    else:
        L = 2 * max(a) + 1
        R = random.randint(L, 2 * 10 ** 9)
elif mode == 5:
    L = 2 * 10 ** 9 - random.randint(10 ** 6, 2 * 10 ** 6)
    R = L + random.randint(0, 10 ** 6)
else:
    L, R = sorted((random.randint(1, 2 * A), random.randint(1, 2 * A)))
L = max(1, min(2 * 10 ** 9, L))
R = max(L, min(2 * 10 ** 9, R))
print(n, L, R)
print(' '.join(map(str, a)))
