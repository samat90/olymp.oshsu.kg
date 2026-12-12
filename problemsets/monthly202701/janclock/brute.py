# Goes hour by hour and finds the exact moments inside each hour with fractions (only for short spans).
import sys
from fractions import Fraction

d = sys.stdin.read().split()
T = int(d[0])
out = []


def sec(day, hms):
    h, m, s = (int(x) for x in hms.split(':'))
    return (int(day) - 1) * 86400 + h * 3600 + m * 60 + s


for q in range(T):
    t1 = sec(d[1 + 4 * q], d[2 + 4 * q])
    t2 = sec(d[3 + 4 * q], d[4 + 4 * q])
    cnt = {0: 0, 90: 0, 180: 0, 270: 0}
    for H in range(t1 // 3600, t2 // 3600 + 1):
        h = H % 12
        # in minute m of this hour the minute hand is at 6 m degrees, the hour hand at 30 h + m / 2
        for target in cnt:
            for j in range(-3, 4):
                m = Fraction(30 * h + target + 360 * j) / Fraction(11, 2)
                if 0 <= m < 60:
                    moment = H * 3600 + m * 60
                    if t1 <= moment <= t2:
                        cnt[target] += 1
    out.append('%d %d %d' % (cnt[0], cnt[90] + cnt[270], cnt[180]))
print('\n'.join(out))
