import sys
from collections import deque
# search over states (village, set of visited villages)
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
a = [int(x) for x in d[2:2 + n]]
g = [[] for _ in range(n)]
for i in range(m):
    u, v = int(d[2 + n + 2 * i]) - 1, int(d[3 + n + 2 * i]) - 1
    g[u].append(v)
start = (0, 1)
seen = {start}
q = deque([start])
best = -1
while q:
    u, mask = q.popleft()
    if u == n - 1:
        best = max(best, sum(a[i] for i in range(n) if mask >> i & 1))
    for v in g[u]:
        s = (v, mask | 1 << v)
        if s not in seen:
            seen.add(s)
            q.append(s)
print(best)
