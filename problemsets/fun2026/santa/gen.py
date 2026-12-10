import random
import sys

k = int(sys.argv[1])
r = random.Random('santa%d' % k)
if k > 10:
    n = r.randint(1, 6)
else:
    n = [1, 5, 7, 12, 100, 2000, 20000, 100000, 200000, 200000][k - 1]
a = list(range(1, n + 1))
if k == 9:  # всё сидит на месте
    pass
elif k == 10:  # один большой круг
    r.shuffle(a)
    b = [0] * n
    for i in range(n):
        b[a[i] - 1] = a[(i + 1) % n]
    a = b
elif k in (5, 6, 7, 8) and k % 2:
    r.shuffle(a)
else:
    # смесь коротких циклов
    r.shuffle(a)
    b = list(range(1, n + 1))
    i = 0
    while i < n:
        L = r.randint(1, 4)
        grp = a[i:i + L]
        for j in range(len(grp)):
            b[grp[j] - 1] = grp[(j + 1) % len(grp)]
        i += L
    a = b
print(n)
print(*a)
