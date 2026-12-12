# Writes down every trip length and sorts them (only for small n).
import sys

d = sys.stdin.read().split()
n, k = int(d[0]), int(d[1])
a = [int(x) for x in d[2:2 + n]]
sums = []
for i in range(n):
    s = 0
    for j in range(i, n):
        s += a[j]
        sums.append(s)
sums.sort()
print(sums[k - 1])
