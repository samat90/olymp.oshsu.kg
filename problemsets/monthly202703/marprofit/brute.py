# Every period (l, r) directly: O(n^2) with a running sum.
import sys

d = sys.stdin.read().split()
n, K = int(d[0]), int(d[1])
a = [int(x) for x in d[2:2 + n]]
total = 0
best = 0
for l in range(n):
    s = 0
    for r in range(l, n):
        s += a[r]
        if s == K:
            total += 1
            if r - l + 1 > best:
                best = r - l + 1
print(total, best)
