import random
import sys

kk = int(sys.argv[1])
r = random.Random('lift%d' % kk)
if kk > 10:
    n = r.randint(1, 14)
    k = r.randint(1, 3)
    mx = n
else:
    n = [10, 15, 40, 300, 2000, 10000, 30000, 70000, 100000, 100000][kk - 1]
    k = [2, 3, 3, 4, 4, 5, 6, 6, 2, 2][kk - 1]
    mx = [4, 6, 12, 60, 400, 3000, 20000, 60000, 99999, 99999][kk - 1]
ds = []
while len(ds) < k:
    d = r.randint(1, max(1, min(mx, n)))
    if r.random() < 0.5:
        d = -d
    ds.append(d)
if kk == 9:  # длинная цепочка: шаги +1 и -99998, цель на другом конце
    ds = [1, -99998]
    s, g = 1, 100000
elif kk == 10:  # недостижимая цель: все шаги кратны 7, цель не кратна
    ds = [7 * r.randint(1, 5000), -7 * r.randint(1, 5000)]
    s, g = 1, 99999
else:
    s, g = r.randint(1, n), r.randint(1, n)
print(n, s, g, len(ds))
print(*ds)
