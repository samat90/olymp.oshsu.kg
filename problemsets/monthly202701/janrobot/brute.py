# Makes all k steps one by one and keeps the set of visited cells (only for small k).
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
g = d[2:2 + n]
r, c, k = int(d[2 + n]), int(d[3 + n]), int(d[4 + n])
visited = {(r, c)}
for _ in range(k):
    ch = g[r - 1][c - 1]
    if ch == 'U':
        r = r - 1 if r > 1 else n
    elif ch == 'D':
        r = r + 1 if r < n else 1
    elif ch == 'L':
        c = c - 1 if c > 1 else m
    else:
        c = c + 1 if c < m else 1
    visited.add((r, c))
print(r, c, len(visited))
