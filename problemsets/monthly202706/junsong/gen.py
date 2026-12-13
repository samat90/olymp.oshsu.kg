"""gen.py n m alphabet mode seed: mode 0 two random strings, 1 t is s with random edits, 2 t is s with a few
edits (small answer), 3 t is s shifted by a block (deleting and inserting beats replacing), 4 the same string,
5 periodic strings"""
import random
import sys

n, m, k, mode, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 1931 + n * 7 + m * 13 + k * 29 + mode)
abc = 'abcdefghijklmnopqrstuvwxyz'[:k]


def word(length):
    return ''.join(rnd.choice(abc) for _ in range(length))


def damage(x, count, length):
    x = list(x)
    for _ in range(count):
        op = rnd.randrange(3)
        if op == 0 and len(x) > 1:
            del x[rnd.randrange(len(x))]
        elif op == 1 and len(x) < 5000:
            x.insert(rnd.randint(0, len(x)), rnd.choice(abc))
        elif x:
            x[rnd.randrange(len(x))] = rnd.choice(abc)
    while len(x) > length:
        del x[rnd.randrange(len(x))]
    while len(x) < length:
        x.insert(rnd.randint(0, len(x)), rnd.choice(abc))
    return ''.join(x)


s = word(n)
if mode == 0:
    t = word(m)
elif mode == 1:
    t = damage(s, max(1, n // 4), m)
elif mode == 2:
    t = damage(s, rnd.randint(1, 5), m)
elif mode == 3:
    cut = rnd.randint(1, max(1, min(50, n - 1)))
    t = (s[cut:] + word(cut))[:m]
    if len(t) < m:
        t += word(m - len(t))
elif mode == 4:
    t = s[:m] + word(max(0, m - n))
else:
    period = word(rnd.randint(2, 6))
    s = (period * (n // len(period) + 1))[:n]
    other = period[1:] + period[:1]
    t = (other * (m // len(other) + 1))[:m]
print(s)
print(t)
