# Direct: plant every rectangle cell by cell, then sum every frame cell by cell (small fields only).
import sys

d = list(map(int, sys.stdin.read().split()))
n, m, q, a, b = d[:5]
g = [[0] * m for _ in range(n)]
p = 5
for _ in range(q):
    r1, c1, r2, c2, v = d[p:p + 5]
    p += 5
    for i in range(r1 - 1, r2):
        for j in range(c1 - 1, c2):
            g[i][j] += v
best = None
cnt = 0
for i in range(n - a + 1):
    for j in range(m - b + 1):
        s = 0
        for x in range(i, i + a):
            for y in range(j, j + b):
                s += g[x][y]
        if best is None or s > best:
            best, cnt = s, 1
        elif s == best:
            cnt += 1
print(best, cnt)
