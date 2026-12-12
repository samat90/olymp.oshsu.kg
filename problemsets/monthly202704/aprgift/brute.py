# For every left end walks right until the window has everything (only for small n).
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
t = [int(x) for x in d[2:2 + n]]
c = [0] + [int(x) for x in d[2 + n:2 + n + m]]
best = None
for l in range(n):
    have = [0] * (m + 1)
    for r in range(l, n):
        have[t[r]] += 1
        if best is not None and r - l + 1 >= best[0]:
            break
        if all(have[j] >= c[j] for j in range(1, m + 1)):
            if best is None or r - l + 1 < best[0]:
                best = (r - l + 1, l + 1)
            break
print(-1 if best is None else '%d %d' % best)
