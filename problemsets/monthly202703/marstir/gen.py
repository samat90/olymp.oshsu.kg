"""gen.py n maxA mode seed: mode 0 random T around half of the total, 1 T is larger than the total (answer -1),
2 T equals the total (everybody is needed), 3 T = 1, 4 all a equal, 5 T just above a sum of the k largest,
6 many small values and a few big ones"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 6007 + n * 13 + mode)
a = [random.randint(1, A) for _ in range(n)]
if mode == 4:
    a = [random.randint(1, A)] * n
if mode == 6:
    a = [random.randint(1, max(1, A // 1000)) for _ in range(n)]
    for _ in range(min(n, 20)):
        a[random.randrange(n)] = random.randint(max(1, A // 2), A)
total = sum(a)
if mode == 0 or mode == 4 or mode == 6:
    T = random.randint(1, total)
elif mode == 1:
    T = min(10 ** 15, total + random.randint(1, max(1, A)))
elif mode == 2:
    T = total
elif mode == 3:
    T = 1
else:
    s = sorted(a, reverse=True)
    k = random.randint(1, n)
    T = min(total, sum(s[:k]) + 1) if k < n else total
print(n, T)
print(' '.join(map(str, a)))
