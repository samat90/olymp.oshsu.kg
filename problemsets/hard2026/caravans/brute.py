import sys
from itertools import permutations
# every caravan picks a path, all paths pairwise disjoint, gates all different: plain backtracking
d = list(map(int, sys.stdin.read().split()))
k, H, m = d[0], d[1], d[2]
a = d[3:3 + k]
b = d[3 + k:3 + 2 * k]
closed = set()
pos = 3 + 2 * k
for _ in range(m):
    closed.add((d[pos], d[pos + 1]))
    pos += 2


def paths(x, y, tx):
    if (x, y) in closed or x > tx or y > H:
        return []
    if (x, y) == (tx, H):
        return [[(x, y)]]
    res = []
    for p in paths(x + 1, y, tx) + paths(x, y + 1, tx):
        res.append([(x, y)] + p)
    return res


P = {}
for i in range(k):
    for j in range(k):
        P[i, j] = [frozenset(p) for p in paths(a[i], 0, b[j])]
total = 0
for perm in permutations(range(k)):
    def go(i, used):
        if i == k:
            return 1
        s = 0
        for p in P[i, perm[i]]:
            if not (p & used):
                s += go(i + 1, used | p)
        return s
    total += go(0, frozenset())
print(total % 998244353)
