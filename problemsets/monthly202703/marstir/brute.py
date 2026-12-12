# Full search: try every subset of neighbours, keep the smallest one whose total is at least T.
import sys

d = sys.stdin.read().split()
n, T = int(d[0]), int(d[1])
a = [int(x) for x in d[2:2 + n]]
best = -1
for mask in range(1 << n):
    s = 0
    cnt = 0
    for i in range(n):
        if mask >> i & 1:
            s += a[i]
            cnt += 1
    if s >= T and (best == -1 or cnt < best):
        best = cnt
print(best)
