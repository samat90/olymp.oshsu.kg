"""gen.py q maxR mode seed: mode 0 random, 1 ends at palindromes and next to them, 2 ends at powers of ten and
at 99...9, 3 short segments with no palindrome, 4 halves like 1000 and 9999 (borrow in the half), 5 l = r"""
import random
import sys

q, R, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 2203 + mode * 11 + R % 997)


def pal_near(limit):
    s = str(random.randint(1, limit))
    h = s[:(len(s) + 1) // 2]
    p = int(h + (h[:-1] if len(s) % 2 else h)[::-1])
    return max(1, min(limit, p + random.randint(-1, 1)))


def any_value():
    if mode == 1:
        return pal_near(R)
    if mode == 2:
        k = random.randint(0, len(str(R)) - 1)
        return max(1, min(R, 10 ** k + random.randint(-1, 1)))
    if mode == 4:
        k = random.randint(1, len(str(R)) - 1)
        v = int('1' + '0' * k) if random.random() < 0.5 else int('9' * k)
        return max(1, min(R, v + random.randint(-2, 2)))
    return random.randint(1, R)


rows = []
for i in range(q):
    if mode == 3:
        a = random.randint(10, R)
        s = str(a)
        h = s[:(len(s) + 1) // 2]
        p = int(h + (h[:-1] if len(s) % 2 else h)[::-1])
        a = min(R, p + 1)
        b = min(R, a + random.randint(0, 5))
    elif mode == 5:
        a = b = any_value() if random.random() < 0.5 else pal_near(R)
    else:
        a, b = any_value(), any_value()
        if i == 0:
            a, b = 1, R
    if a > b:
        a, b = b, a
    rows.append('%d %d' % (a, b))
print(q)
print('\n'.join(rows))
