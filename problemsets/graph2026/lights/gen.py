import random
import sys
# gen.py n m mode seed   (m is an upper bound)
#   rand      a random tree plus random lines, all costs up to 1e9
#   cheap     stations are cheap compared with lines (many stations)
#   costly    stations are expensive (almost one network with one station)
#   clusters  groups with cheap lines inside and expensive lines between them
#   none      no lines at all (a station in every village)
#   line      villages along a valley, lines between neighbours
#   equal     all costs equal or nearly equal (many optimal plans)
n, m, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
BIG = 10 ** 9
edges = []


def tree(nodes, lo, hi):
    for i in range(1, len(nodes)):
        edges.append((nodes[i], nodes[r.randrange(i)], r.randint(lo, hi)))


def fill(nodes, count, lo, hi):
    nodes = list(nodes)
    for _ in range(count):
        a, b = r.choice(nodes), r.choice(nodes)
        if a != b:
            edges.append((a, b, r.randint(lo, hi)))


if mode == 'rand':
    c = [r.randint(1, BIG) for _ in range(n)]
    tree(list(range(n)), 1, BIG)
    fill(range(n), m - len(edges), 1, BIG)
elif mode == 'cheap':
    c = [r.randint(1, 10 ** 6) for _ in range(n)]
    tree(list(range(n)), 1, BIG)
    fill(range(n), m - len(edges), 10 ** 5, BIG)
elif mode == 'costly':
    c = [r.randint(BIG // 2, BIG) for _ in range(n)]
    tree(list(range(n)), 1, 10 ** 6)
    fill(range(n), m - len(edges), 1, 10 ** 7)
elif mode == 'clusters':
    parts = max(1, min(n, r.randint(2, max(2, n // 5))))
    groups = [[] for _ in range(parts)]
    for v in range(n):
        groups[r.randrange(parts)].append(v)
    groups = [g for g in groups if g]
    c = [r.randint(10 ** 6, 10 ** 8) for _ in range(n)]
    for g in groups:
        tree(g, 1, 10 ** 5)
    inner = (m - len(edges)) * 2 // 3
    for _ in range(inner):
        g = r.choice(groups)
        if len(g) > 1:
            a, b = r.sample(g, 2)
            edges.append((a, b, r.randint(1, 10 ** 6)))
    fill(range(n), m - len(edges), 10 ** 6, 3 * 10 ** 8)
elif mode == 'none':
    c = [r.randint(1, BIG) for _ in range(n)]
elif mode == 'line':
    c = [r.randint(1, BIG) for _ in range(n)]
    for v in range(1, n):
        edges.append((v - 1, v, r.randint(1, BIG)))
    while len(edges) < m:
        a = r.randrange(n - 1) if n > 1 else 0
        if n > 1:
            edges.append((a, min(n - 1, a + r.randint(1, 3)), r.randint(1, BIG)))
        else:
            break
elif mode == 'equal':
    base = r.randint(1, BIG - 2)
    c = [base + r.randint(0, 2) for _ in range(n)]
    tree(list(range(n)), base, base + 2)
    fill(range(n), m - len(edges), base, base + 2)
else:
    raise SystemExit('mode?')
edges = edges[:m]
order = list(range(n))
r.shuffle(order)
label = {v: order[v] + 1 for v in range(n)}
out = [(label[a], label[b], w) if r.random() < 0.5 else (label[b], label[a], w) for a, b, w in edges]
r.shuffle(out)
cc = [0] * n
for v in range(n):
    cc[label[v] - 1] = c[v]
print(n, len(out))
print(*cc)
if out:
    print('\n'.join('%d %d %d' % e for e in out))
