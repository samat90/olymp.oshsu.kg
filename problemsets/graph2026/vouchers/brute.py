import sys
# every simple route from 1 to n; its price is the sum of its roads without the k most expensive ones
sys.setrecursionlimit(10000)
d = sys.stdin.read().split()
n, m, k = int(d[0]), int(d[1]), int(d[2])
g = [[] for _ in range(n + 1)]
for i in range(m):
    u, v, w = int(d[3 + 3 * i]), int(d[4 + 3 * i]), int(d[5 + 3 * i])
    g[u].append((v, w))
    g[v].append((u, w))
best = [None]
seen = [False] * (n + 1)
path = []


def go(u):
    if u == n:
        ws = sorted(path)
        price = sum(ws[:max(0, len(ws) - k)])
        if best[0] is None or price < best[0]:
            best[0] = price
        return
    seen[u] = True
    for v, w in g[u]:
        if not seen[v]:
            path.append(w)
            go(v)
            path.pop()
    seen[u] = False


go(1)
print(-1 if best[0] is None else best[0])
