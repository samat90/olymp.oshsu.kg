import sys
from collections import deque
d = sys.stdin.read().split()
n, q = int(d[0]), int(d[1])
edges = set()
pos = 2
out = []
for _ in range(q):
    c, u, v = d[pos], int(d[pos + 1]), int(d[pos + 2])
    pos += 3
    e = (min(u, v), max(u, v))
    if c == '+':
        edges.add(e)
    else:
        edges.remove(e)
    adj = [[] for _ in range(n + 1)]
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
    col = [-1] * (n + 1)
    comps = 0
    ok = 1
    for s in range(1, n + 1):
        if col[s] != -1:
            continue
        comps += 1
        col[s] = 0
        dq = deque([s])
        while dq:
            x = dq.popleft()
            for y in adj[x]:
                if col[y] == -1:
                    col[y] = col[x] ^ 1
                    dq.append(y)
                elif col[y] == col[x]:
                    ok = 0
    out.append('%d %d' % (comps, ok))
print('\n'.join(out))
