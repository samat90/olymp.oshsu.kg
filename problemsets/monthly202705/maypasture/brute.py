# Disjoint set union over all pairs of neighbouring grass cells (a different method from the search).
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
g = d[2:2 + n]
parent = list(range(n * m))


def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for i in range(n):
    for j in range(m):
        if g[i][j] != '#':
            continue
        if i + 1 < n and g[i + 1][j] == '#':
            parent[find(i * m + j)] = find((i + 1) * m + j)
        if j + 1 < m and g[i][j + 1] == '#':
            parent[find(i * m + j)] = find(i * m + j + 1)
size = {}
for i in range(n):
    for j in range(m):
        if g[i][j] == '#':
            r = find(i * m + j)
            size[r] = size.get(r, 0) + 1
print(len(size), max(size.values()) if size else 0)
