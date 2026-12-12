"""gen.py T maxD mode seed: mode 0 random moments, 1 ends at whole three-hour marks (03:00, 06:00, ...) and
next to them, 2 equal ends, 3 whole days, 4 the largest days and longest spans, 5 ends right before and after
the moments when the hands meet, are perpendicular or opposite"""
import random
import sys

T, D, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 7307 + mode * 23 + D % 1013)
DAY = 86400
LIMIT = D * DAY - 1  # the last second of day D


def event_near(lo, hi):
    """a whole second next to a moment when 11 t is a multiple of 10800"""
    j = random.randint(lo * 11 // 10800, max(lo * 11 // 10800, hi * 11 // 10800))
    t = 10800 * j // 11 + random.randint(-1, 1)
    return max(0, min(LIMIT, t))


rows = []
for i in range(T):
    a = random.randint(0, LIMIT)
    span = random.choice([10, 3600, 43200, DAY, 10 * DAY, LIMIT])
    b = min(LIMIT, a + random.randint(0, span))
    if mode == 1:
        a = max(0, min(LIMIT, 10800 * random.randint(0, LIMIT // 10800) + random.randint(-1, 1)))
        b = max(0, min(LIMIT, 10800 * random.randint(0, LIMIT // 10800) + random.randint(-1, 1)))
    elif mode == 2:
        b = a if random.random() < 0.5 else event_near(a, a)
        a = b
    elif mode == 3:
        d1 = random.randint(0, D - 1)
        d2 = random.randint(d1, min(D - 1, d1 + random.choice([0, 1, 5, D])))
        a, b = d1 * DAY, d2 * DAY + DAY - 1
        if random.random() < 0.3:
            b = min(LIMIT, b + 1)
    elif mode == 4:
        a = random.randint(0, min(LIMIT, 10 * DAY))
        b = LIMIT - random.randint(0, 10 * DAY)
        if i == 0:
            a, b = 0, LIMIT
    elif mode == 5:
        a = event_near(a, a)
        b = event_near(b, b)
    if a > b:
        a, b = b, a


    def fmt(t):
        d, s = divmod(t, DAY)
        return '%d %02d:%02d:%02d' % (d + 1, s // 3600, s // 60 % 60, s % 60)
    rows.append(fmt(a) + ' ' + fmt(b))
print(T)
print('\n'.join(rows))
