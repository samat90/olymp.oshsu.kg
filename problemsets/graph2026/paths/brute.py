import sys
# every simple route from 1 to n by depth-first search; the shortest ones are counted
sys.setrecursionlimit(10000)
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
g = [[] for _ in range(n + 1)]
for i in range(m):
    u, v = int(d[2 + 2 * i]), int(d[3 + 2 * i])
    g[u].append(v)
    g[v].append(u)
best = [None, 0]
seen = [False] * (n + 1)


def go(u, length):
    if best[0] is not None and length > best[0]:
        return
    if u == n:
        if best[0] is None or length < best[0]:
            best[0], best[1] = length, 0
        best[1] += 1
        return
    seen[u] = True
    for v in g[u]:
        if not seen[v]:
            go(v, length + 1)
    seen[u] = False


go(1, 0)
print(-1 if best[0] is None else '%d %d' % (best[0], best[1] % 1000000007))
