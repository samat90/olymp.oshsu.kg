import random
import sys

k = int(sys.argv[1])
r = random.Random('cipher%d' % k)
if k > 10:
    n, t = r.randint(1, 9), r.randint(1, 40)
else:
    n = [5, 7, 12, 100, 1000, 10000, 50000, 99999, 100000, 100000][k - 1]
    t = [1, 3, 10 ** 3, 10 ** 9, 10 ** 12, 10 ** 18, 123456789012345678, 10 ** 18, 10 ** 18 - 1, 999999999999999989][k - 1]
    if k <= 3:
        t = [1, 3, 10][k - 1]
al = 'abcdefghijklmnopqrstuvwxyz' if k != 5 else 'ab'
print(t)
print(''.join(r.choice(al) for _ in range(n)))
