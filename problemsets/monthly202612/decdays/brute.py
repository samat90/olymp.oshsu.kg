# Independent check: the Gregorian calendar repeats every 400 years (146097 days), the rest is Python's datetime.
import datetime
import sys

d = sys.stdin.read().split()
q = int(d[0])
out = []
for i in range(q):
    day, month, year = (int(x) for x in d[1 + 2 * i].split('.'))
    k = int(d[2 + 2 * i])
    cycles, k = divmod(k, 146097)
    r = datetime.date(year, month, day) + datetime.timedelta(days=k)
    out.append('%02d.%02d.%d' % (r.day, r.month, r.year + 400 * cycles))
print('\n'.join(out))
