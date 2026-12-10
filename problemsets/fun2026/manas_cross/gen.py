import random
import sys

k = int(sys.argv[1])
r = random.Random('manas%d' % k)
if k > 10:
    n, L, T, V = r.randint(2, 7), r.randint(1, 30), r.randint(1, 20), 6
else:
    n = [4, 8, 30, 200, 2000, 10000, 50000, 80000, 100000, 100000][k - 1]
    L = [50, 100, 1000, 10 ** 5, 10 ** 6, 12345, 10 ** 7, 777777, 1, 1000000007 % 10 ** 9][k - 1]
    T = [10, 50, 300, 1000, 5000, 20000, 100000, 99999, 100000, 100000][k - 1]
    V = [6, 10, 30, 100, 300, 1000, 1000, 1000, 1000, 1000][k - 1]
v = [r.randint(-V, V) for _ in range(n)]
if n > 1 and len(set(v)) == 1:
    v[0] += 1
print(n, L, T)
print(*v)
