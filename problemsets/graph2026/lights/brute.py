import sys
# every subset of lines; in each part of the network the cheapest station is built
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
c = [0] + [int(x) for x in d[2:2 + n]]
e = [(int(d[2 + n + 3 * i]), int(d[3 + n + 3 * i]), int(d[4 + n + 3 * i])) for i in range(m)]
best = None
for mask in range(1 << m):
    par = list(range(n + 1))

    def find(x):
        while par[x] != x:
            x = par[x]
        return x
    cost = 0
    for i in range(m):
        if mask >> i & 1:
            a, b, w = e[i]
            cost += w
            par[find(a)] = find(b)
    cheapest = {}
    for v in range(1, n + 1):
        root = find(v)
        cheapest[root] = min(cheapest.get(root, c[v]), c[v])
    cost += sum(cheapest.values())
    if best is None or cost < best:
        best = cost
print(best)
