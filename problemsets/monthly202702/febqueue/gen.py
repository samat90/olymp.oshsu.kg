"""gen.py n maxA mode seed: mode 0 random in 1..maxA, 1 sorted (answer 0), 2 sorted in decreasing order
(the largest answer), 3 all equal, 4 only a few distinct values, 5 nearly sorted (a few random swaps),
6 decreasing with many equal values, 7 two sorted halves (big one first)"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 7331 + n * 3 + mode * 17 + A % 1013)
if mode == 0:
    a = [random.randint(1, A) for _ in range(n)]
elif mode == 1:
    a = sorted(random.randint(1, A) for _ in range(n))
elif mode == 2:
    a = sorted(random.sample(range(1, A + 1), n) if A >= n else [random.randint(1, A) for _ in range(n)],
               reverse=True)
elif mode == 3:
    a = [random.randint(1, A)] * n
elif mode == 4:
    vals = [random.randint(1, A) for _ in range(3)]
    a = [random.choice(vals) for _ in range(n)]
elif mode == 5:
    a = sorted(random.randint(1, A) for _ in range(n))
    for _ in range(max(1, n // 100)):
        i, j = random.randrange(n), random.randrange(n)
        a[i], a[j] = a[j], a[i]
elif mode == 6:
    a = sorted((random.randint(1, 10) for _ in range(n)), reverse=True)
    a = [min(A, x * (A // 10) if A >= 10 else x) for x in a]
else:
    h = n // 2
    big = sorted(random.randint(A // 2 + 1, A) for _ in range(h))
    small = sorted(random.randint(1, max(1, A // 2)) for _ in range(n - h))
    a = big + small
print(n)
print(' '.join(map(str, a)))
