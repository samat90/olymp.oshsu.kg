import random
import sys

k = int(sys.argv[1])
r = random.Random('portions%d' % k)
if k > 10:
    n, m, v = r.randint(1, 6), r.randint(1, 6), r.choice([4, 10, 30])
elif k <= 3:
    n, m, v = r.randint(3, 6), r.randint(3, 6), [8, 15, 30][k - 1]
else:
    n = m = [20, 200, 2000, 20000, 60000, 120000, 200000][k - 4]
    v = [50, 1000, 10 ** 5, 10 ** 6, 10 ** 8, 10 ** 9, 10 ** 9][k - 4]
    if k == 10:
        m = 150000
a = [r.randint(1, v) for _ in range(n)]
b = [r.randint(1, 2 * v) for _ in range(m)]
print(n, m)
print(*a)
print(*b)
