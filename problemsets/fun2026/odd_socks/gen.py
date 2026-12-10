import random
import sys

k = int(sys.argv[1])
r = random.Random('socks%d' % k)
if k > 10:
    pairs, V = r.randint(0, 4), 8
else:
    pairs = [1, 3, 8, 50, 500, 5000, 50000, 150000, 249990, 249999][k - 1]
    V = [6, 12, 40, 200, 10 ** 4, 10 ** 6, 10 ** 9, 10 ** 9, 10 ** 9, 10 ** 9][k - 1]
a, b = r.sample(range(1, V + 1), 2)
arr = [a, b]
for _ in range(pairs):
    c = r.randint(1, V)
    arr += [c, c]
if k in (8, 9, 10):  # цвета с большой кратностью
    c = r.randint(1, V)
    arr += [c] * (2 * r.randint(1, 3))
r.shuffle(arr)
print(len(arr))
print(*arr)
