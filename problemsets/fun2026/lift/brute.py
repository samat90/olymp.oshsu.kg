import sys


def main():
    data = sys.stdin.read().split()
    n, s, g, k = map(int, data[:4])
    ds = list(map(int, data[4:4 + k]))
    INF = 10 ** 9
    dist = [INF] * (n + 1)
    dist[s] = 0
    changed = True
    while changed:
        changed = False
        for v in range(1, n + 1):
            if dist[v] == INF:
                continue
            for d in ds:
                u = v + d
                if 1 <= u <= n and dist[v] + 1 < dist[u]:
                    dist[u] = dist[v] + 1
                    changed = True
    print(dist[g] if dist[g] < INF else -1)


main()
