"""gen.py n maxA mode seed: mode 0 random K from a random period, 1 values in [-A, A] and K = 0,
2 small values and K a small number, 3 all values equal and K a multiple of them, 4 nonnegative values,
5 all zero and K = 0 (the largest count), 6 K that no period gives, 7 alternating +x and -x, K = 0 or x,
8 large values with K = 10^14-ish built from a long period, 9 values in {-1, 0, 1} with K in [-2, 2]"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 5651 + n * 3 + mode)


def period_sum(a):
    l = random.randrange(len(a))
    r = random.randrange(l, len(a))
    return sum(a[l:r + 1])


if mode == 0:
    a = [random.randint(-A, A) for _ in range(n)]
    K = period_sum(a)
elif mode == 1:
    a = [random.randint(-A, A) for _ in range(n)]
    K = 0
elif mode == 2:
    a = [random.randint(-A, A) for _ in range(n)]
    K = random.randint(-A, A)
elif mode == 3:
    v = random.choice([-1, 1]) * random.randint(1, A)
    a = [v] * n
    K = v * random.randint(1, n)
elif mode == 4:
    a = [random.randint(0, A) for _ in range(n)]
    K = period_sum(a)
elif mode == 5:
    a = [0] * n
    K = 0
elif mode == 6:
    a = [random.choice([-1, 1]) * 2 * random.randint(1, max(1, A // 2)) for _ in range(n)]
    K = 2 * random.randint(-A, A) + 1
elif mode == 7:
    x = random.randint(1, A)
    a = [x if i % 2 == 0 else -x for i in range(n)]
    K = random.choice([0, x])
elif mode == 8:
    a = [random.randint(A // 2, A) * (1 if random.random() < 0.95 else -1) for _ in range(n)]
    K = sum(a[n // 4: n - n // 4])
else:
    a = [random.randint(-1, 1) for _ in range(n)]
    K = random.randint(-2, 2)
assert abs(K) <= 10 ** 14 and all(abs(x) <= 10 ** 9 for x in a)
print(n, K)
print(' '.join(map(str, a)))
