import random
import sys

k = int(sys.argv[1])
r = random.Random('minibus%d' % k)
if k > 10:
    n, V = r.randint(1, 5), 40
    T = r.randint(0, 45)
else:
    n = [3, 6, 20, 100, 1000, 5000, 20000, 50000, 100000, 100000][k - 1]
    V = [30, 60, 300, 10 ** 4, 10 ** 6, 10 ** 8, 10 ** 9, 10 ** 9, 10 ** 9, 10 ** 9][k - 1]
    T = r.randint(0, V)
    if k == 9:
        T = 10 ** 9
    if k == 10:
        T = V // 2
print(n, T)
for _ in range(n):
    s = r.randint(0, V)
    e = r.randint(s, V)
    if k == 10:
        e = r.randint(s, min(V, s + 100))
    d = r.randint(1, max(1, (e - s) // r.choice([1, 2, 5, 50])) if e > s else 5)
    print(s, d, e)
