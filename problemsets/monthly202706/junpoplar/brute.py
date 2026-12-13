import sys

d = sys.stdin.read().split()
n = int(d[0])
h = [int(x) for x in d[1:1 + n]]
best = [1] * n
for i in range(n):
    hi = h[i]
    b = 1
    for j in range(i):
        if h[j] < hi and best[j] + 1 > b:
            b = best[j] + 1
    best[i] = b
print(max(best))
