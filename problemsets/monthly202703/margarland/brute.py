# Direct: add every garland to every point it covers (only for small L).
import sys

d = sys.stdin.read().split()
m, L, k = int(d[0]), int(d[1]), int(d[2])
b = [0] * (L + 1)
for i in range(m):
    l, r, w = int(d[3 + 3 * i]), int(d[4 + 3 * i]), int(d[5 + 3 * i])
    for x in range(l, r + 1):
        b[x] += w
vals = b[1:]
print(max(vals), sum(1 for v in vals if v >= k))
