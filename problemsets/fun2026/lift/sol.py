import sys
from collections import deque


def main():
    data = sys.stdin.read().split()
    n, s, g, k = map(int, data[:4])
    ds = list(map(int, data[4:4 + k]))
    dist = [-1] * (n + 1)
    dist[s] = 0
    q = deque([s])
    while q:
        v = q.popleft()
        if v == g:
            break
        for d in ds:
            u = v + d
            if 1 <= u <= n and dist[u] < 0:
                dist[u] = dist[v] + 1
                q.append(u)
    print(dist[g])


main()
