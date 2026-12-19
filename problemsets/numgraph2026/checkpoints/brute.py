import heapq
import sys
# remove every town in turn and see whether the fastest time from 1 to n gets worse
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
g = [[] for _ in range(n + 1)]
for i in range(m):
    u, v, c = int(d[2 + 3 * i]), int(d[3 + 3 * i]), int(d[4 + 3 * i])
    g[u].append((v, c))
    g[v].append((u, c))


def fastest(banned):
    dist = [None] * (n + 1)
    pq = [(0, 1)]
    while pq:
        du, u = heapq.heappop(pq)
        if dist[u] is not None:
            continue
        dist[u] = du
        for v, c in g[u]:
            if v != banned and dist[v] is None:
                heapq.heappush(pq, (du + c, v))
    return dist[n]


best = fastest(0)
ans = [v for v in range(1, n + 1) if v in (1, n) or fastest(v) != best]
print(len(ans))
print(*ans)
