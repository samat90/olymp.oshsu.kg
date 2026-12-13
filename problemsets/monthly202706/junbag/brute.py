import sys

d = sys.stdin.read().split()
n, cap = int(d[0]), int(d[1])
items = [(int(d[2 + 2 * i]), int(d[3 + 2 * i])) for i in range(n)]
best = 0
for mask in range(1 << n):
    w = v = 0
    for i in range(n):
        if mask >> i & 1:
            w += items[i][0]
            v += items[i][1]
    if w <= cap:
        best = max(best, v)
print(best)
