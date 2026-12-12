"""gen.py n q maxC mode seed: mode 0 random, 1 all days crowded (c >= k), 2 no crowded days, 3 c equal to k or k - 1,
4 every question covers almost the whole range, 5 all c = maxC (largest sums), 6 short questions and many zeros"""
import random
import sys

n, q, C, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 9173 + n * 7 + q * 3 + mode)
k = random.randint(1, max(1, C))
c = [random.randint(0, C) for _ in range(n)]
if mode == 1:
    k = random.randint(1, max(1, C // 2))
    c = [random.randint(k, C) for _ in range(n)]
elif mode == 2:
    k = C
    c = [random.randint(0, C - 1) if C > 0 else 0 for _ in range(n)]
elif mode == 3:
    k = random.randint(1, C) if C > 0 else 1
    c = [k - random.randint(0, 1) for _ in range(n)]
elif mode == 5:
    k = C
    c = [C] * n
elif mode == 6:
    c = [0 if random.random() < 0.7 else random.randint(0, C) for _ in range(n)]
k = max(1, k)
rows = []
for _ in range(q):
    if mode == 4:
        l = random.randint(1, min(n, 3))
        r = random.randint(max(l, n - 2), n)
    elif mode == 6:
        l = random.randint(1, n)
        r = min(n, l + random.randint(0, 5))
    else:
        l = random.randint(1, n)
        r = random.randint(l, n)
    rows.append('%d %d' % (l, r))
print(n, q, k)
print(' '.join(map(str, c)))
print('\n'.join(rows))
