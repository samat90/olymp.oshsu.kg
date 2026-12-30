import itertools
import sys
# every choice of the first k letters among the letters of the row; the row is then fixed by its period
d = sys.stdin.read().split()
n, k, s = int(d[0]), int(d[1]), d[2]
best = None
for head in itertools.product(sorted(set(s)), repeat=k):
    t = ''.join(head[i % k] for i in range(n))
    cost = sum(a != b for a, b in zip(s, t))
    if best is None or (cost, t) < best:
        best = (cost, t)
print(best[0])
print(best[1])
