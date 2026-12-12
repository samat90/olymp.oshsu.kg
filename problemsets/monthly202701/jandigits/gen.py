"""gen.py T maxR maxLen mode seed: mode 0 random segments (length up to maxLen), 1 ends at powers of the base and
next to them, 2 ends made of the largest digit b - 1 (like 999...9), 3 single numbers and very short segments,
4 the whole range [1, maxR] and long segments ending near maxR, 5 base 10 and base 9 with the largest sums"""
import random
import sys

T, R, LEN, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 8111 + mode * 41 + R % 1031)


def near_power(b):
    p = 1
    top = []
    while p <= R:
        top.append(p)
        p *= b
    x = random.choice(top) + random.randint(-2, 2)
    return max(1, min(R, x))


def all_max(b):
    p = 1
    while p * b - 1 <= R:
        p *= b
    k = random.randint(1, 4)
    x = p - 1 - (random.randint(0, 1) * (b - 1) * (b ** random.randint(0, 2)) if k == 1 else 0)
    return max(1, min(R, x))


rows = []
for i in range(T):
    b = random.randint(2, 10)
    l = random.randint(1, R)
    r = min(R, l + random.randint(0, LEN))
    if mode == 1:
        l, r = sorted((near_power(b), near_power(b) if random.random() < 0.7 else random.randint(1, R)))
    elif mode == 2:
        l, r = sorted((all_max(b) if random.random() < 0.5 else random.randint(1, R), all_max(b)))
    elif mode == 3:
        l = random.randint(1, R)
        r = min(R, l + random.randint(0, 3))
    elif mode == 4:
        l = 1 if random.random() < 0.5 else random.randint(1, 1000)
        r = R - random.randint(0, 1000)
    elif mode == 5:
        b = random.choice([9, 10])
        l = random.randint(1, 100)
        r = R - random.randint(0, 3)
    l = max(1, min(l, r))
    if i == 0 and T > 1:
        l, r = 1, R
    rows.append('%d %d %d' % (l, r, b))
print(T)
print('\n'.join(rows))
