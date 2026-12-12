# Tries every way to give each sheep to one of the shepherds (only for tiny n and m).
# A shepherd at p who must visit points from lo to hi needs (hi - lo) + min(|p - lo|, |p - hi|) seconds.
import sys
from itertools import product

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
p = [int(x) for x in d[2:2 + n]]
s = [int(x) for x in d[2 + n:2 + n + m]]
best = None
for owner in product(range(n), repeat=m):
    worst = 0
    for i in range(n):
        pts = [s[j] for j in range(m) if owner[j] == i]
        if pts:
            lo, hi = min(pts), max(pts)
            worst = max(worst, (hi - lo) + min(abs(p[i] - lo), abs(p[i] - hi)))
    if best is None or worst < best:
        best = worst
print(best)
