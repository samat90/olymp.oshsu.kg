"""gen.py q maxK mode seed: mode 0 random dates, 1 dates near the end of February and of the year,
2 k that land exactly on 29 February, 3 century years (1900, 2000, 2100...), 4 k close to multiples of 146097,
5 the biggest k from the last days of 9000"""
import datetime
import random
import sys

q, K, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 1291 + mode * 17 + K % 977)
rows = []
first, last = datetime.date(1000, 1, 1).toordinal(), datetime.date(9000, 12, 31).toordinal()
for i in range(q):
    k = random.randint(0, K)
    if mode == 1:
        y = random.randint(1000, 9000)
        date = random.choice([datetime.date(y, 2, 27), datetime.date(y, 2, 28), datetime.date(y, 12, 31),
                              datetime.date(y, 3, 1), datetime.date(y, 1, 1)])
        if (y % 4 == 0 and y % 100) or y % 400 == 0:
            date = random.choice([date, datetime.date(y, 2, 29)])
    elif mode == 3:
        y = random.randint(10, 90) * 100
        date = datetime.date(y, random.choice([1, 2, 3, 12]), random.randint(1, 28))
    elif mode == 5:
        date = datetime.date(9000, 12, 31) - datetime.timedelta(days=random.randint(0, 400))
        k = K - random.randint(0, 1000)
    else:
        date = datetime.date.fromordinal(random.randint(first, last))
    if mode == 2:  # aim at a 29 February some years later
        y = date.year + random.randint(0, min(800, max(0, 9000 - date.year)))
        y -= y % 4
        if y % 100 == 0 and y % 400:
            y -= 4
        if y > date.year + 1:
            k = datetime.date(y, 2, 29).toordinal() - date.toordinal()
    if mode == 4:
        k = 146097 * random.randint(0, K // 146097) + random.randint(-2, 2)
        k = max(0, min(K, k))
    rows.append('%02d.%02d.%04d %d' % (date.day, date.month, date.year, k))
print(q)
print('\n'.join(rows))
