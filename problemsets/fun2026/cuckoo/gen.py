import random
import sys

k = int(sys.argv[1])
r = random.Random('cuckoo%d' % k)


def t(m):
    return '%02d:%02d' % divmod(m, 60)


if k > 10:
    d = r.randint(0, 3)
elif k <= 3:
    d = [0, 1, 2][k - 1]
else:
    d = [7, 365, 10 ** 6, 10 ** 9, 10 ** 12, 10 ** 15, 10 ** 18][k - 4]
x, y = r.randrange(1440), r.randrange(1440)
if d == 0 and x > y:
    x, y = y, x
if k == 10:
    x, y = 0, 1439
if k == 9:
    x, y = 1439, 0
print(t(x), d, t(y))
