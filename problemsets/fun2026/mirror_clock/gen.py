import random
import sys

k = int(sys.argv[1])
r = random.Random('mirror%d' % k)
q = r.randint(1, 5) if k > 10 else [3, 8, 20, 100, 1000, 5000, 20000, 50000, 100000, 100000][k - 1]


def t(m):
    return '%02d:%02d' % divmod(m, 60)


print(q)
for i in range(q):
    if k == 10 and i % 3 == 0:
        x = r.choice([0, 1439, 600, 70, 71])
        y = r.choice([x, (x + 1) % 1440, (x - 1) % 1440])
    else:
        x, y = r.randrange(1440), r.randrange(1440)
    print(t(x), t(y))
