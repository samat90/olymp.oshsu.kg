# Dijkstra with a binary heap over the cells (a different shortest path method).
import heapq
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
g = d[2:2 + n]
INF = float('inf')
dist = [[INF] * m for _ in range(n)]
dist[0][0] = 0
heap = [(0, 0, 0)]
while heap:
    c, x, y = heapq.heappop(heap)
    if c > dist[x][y]:
        continue
    for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if 0 <= a < n and 0 <= b < m:
            diff = int(g[a][b]) - int(g[x][y])
            if abs(diff) <= 1:
                nc = c + (1 if diff == 1 else 0)
                if nc < dist[a][b]:
                    dist[a][b] = nc
                    heapq.heappush(heap, (nc, a, b))
r = dist[n - 1][m - 1]
print(-1 if r == INF else r)
