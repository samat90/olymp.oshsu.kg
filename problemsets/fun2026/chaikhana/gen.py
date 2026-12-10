import random
import sys

k_ = int(sys.argv[1])
r = random.Random('chaikhana%d' % k_)
if k_ > 10:
    n, k, T, D = r.randint(1, 8), r.randint(1, 4), 15, 8
else:
    n = [5, 10, 30, 200, 2000, 20000, 80000, 150000, 200000, 200000][k_ - 1]
    k = [2, 3, 3, 5, 20, 100, 500, 3000, 1, 100000][k_ - 1]
    T = [20, 40, 100, 1000, 10 ** 5, 10 ** 7, 10 ** 8, 10 ** 9, 10 ** 9, 10 ** 9][k_ - 1]
    D = [8, 10, 20, 100, 10 ** 3, 10 ** 5, 10 ** 6, 10 ** 4, 10 ** 6, 10 ** 6][k_ - 1]
ts = sorted(r.randint(0, T) for _ in range(n))
print(n, k)
for t in ts:
    print(t, r.randint(1, D))
