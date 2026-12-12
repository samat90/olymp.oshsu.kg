# Checks every melon for every buyer (only for small inputs).
import sys

d = sys.stdin.read().split()
n, q = int(d[0]), int(d[1])
w = [int(x) for x in d[2:2 + n]]
out = []
p = 2 + n
for _ in range(q):
    l, r = int(d[p]), int(d[p + 1])
    p += 2
    out.append(sum(1 for x in w if l <= x <= r))
print('\n'.join(map(str, out)))
