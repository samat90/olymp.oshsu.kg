# For every village compute all distances by a walk over the tree and sum them up directly.
import sys

d = sys.stdin.read().split()
n = int(d[0])
p = [0] + [int(x) for x in d[1:1 + n]]
adj = [[] for _ in range(n + 1)]
k = 1 + n
for i in range(n - 1):
    u, v, w = int(d[k]), int(d[k + 1]), int(d[k + 2])
    k += 3
    adj[u].append((v, w))
    adj[v].append((u, w))
best = None
for s in range(1, n + 1):
    dist = [-1] * (n + 1)
    dist[s] = 0
    stack = [s]
    while stack:
        v = stack.pop()
        for u, w in adj[v]:
            if dist[u] < 0:
                dist[u] = dist[v] + w
                stack.append(u)
    total = sum(p[u] * dist[u] for u in range(1, n + 1))
    if best is None or total < best[0]:
        best = (total, s)
print(best[0], best[1])
