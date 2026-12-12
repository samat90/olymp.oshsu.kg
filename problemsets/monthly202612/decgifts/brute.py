import sys
from collections import Counter
from math import gcd

d = sys.stdin.read().split()
T = int(d[0])
out = []
for t in range(T):
    n, k, m = (int(x) for x in d[1 + 3 * t:4 + 3 * t])
    if m <= 10 ** 6:
        c, pos = Counter(), 0
        for _ in range(m):
            c[pos] += 1
            pos = (pos + k) % n
        best = max(c.values())
        out.append('%d %d %d' % (len(c), best, sum(1 for v in c.values() if v == best)))
    else:
        L = n // gcd(n, k)
        q, r = divmod(m, L)
        out.append('%d %d %d' % (min(m, L), q + (r > 0), r if r else L))
print('\n'.join(out))
