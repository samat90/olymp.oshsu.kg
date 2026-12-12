# Relax every road again and again until nothing changes (Bellman-Ford with unit lengths).
import sys

d = sys.stdin.read().split()
n, m, k = int(d[0]), int(d[1]), int(d[2])
INF = 10 ** 9
dist = [INF] * (n + 1)
for i in range(k):
    dist[int(d[3 + i])] = 0
p = 3 + k
roads = [(int(d[p + 2 * i]), int(d[p + 2 * i + 1])) for i in range(m)]
changed = True
while changed:
    changed = False
    for a, b in roads:
        if dist[a] + 1 < dist[b]:
            dist[b] = dist[a] + 1
            changed = True
        if dist[b] + 1 < dist[a]:
            dist[a] = dist[b] + 1
            changed = True
print(' '.join(str(x if x < INF else -1) for x in dist[1:]))
