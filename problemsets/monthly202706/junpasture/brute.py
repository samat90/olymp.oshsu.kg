# Every order of visiting, over the shortest ways between pastures (Dijkstra-free: Bellman-Ford style relaxation).
import itertools
import sys

data = sys.stdin.read().split()
n = int(data[0])
d = [[int(data[1 + i * n + j]) for j in range(n)] for i in range(n)]
changed = True
while changed:
    changed = False
    for i in range(n):
        for j in range(n):
            for k in range(n):
                if d[i][k] + d[k][j] < d[i][j]:
                    d[i][j] = d[i][k] + d[k][j]
                    changed = True
best = None
for order in itertools.permutations(range(1, n)):
    route = (0,) + order + (0,)
    total = sum(d[a][b] for a, b in zip(route, route[1:]))
    best = total if best is None or total < best else best
print(best if best is not None else 0)
