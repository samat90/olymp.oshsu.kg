import random
import sys
# gen.py n m mode seed   (towns 1 and n are always connected; m is about the number of roads)
#   rand     random roads, random times
#   ties     many fastest routes: small equal times
#   chain    a long chain with bypass roads that are exactly as fast (bypasses jump over towns)
#   layers   towns in layers, roads between neighbouring layers with equal times (wide layers)
#   bottle   two big groups joined by a few towns that every route must pass
#   tree     a tree (every town on the path from 1 to n is a checkpoint)
n, m, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
BIG = 10 ** 9
edges = []


def link_tree(nodes, wmax):
    for i in range(1, len(nodes)):
        edges.append((nodes[r.randrange(i)], nodes[i], r.randint(1, wmax)))


def extra(nodes, count, wmax):
    for _ in range(count):
        u, v = r.choice(nodes), r.choice(nodes)
        if u != v:
            edges.append((u, v, r.randint(1, wmax)))


start, target = 0, n - 1
nodes = list(range(n))
if mode == 'rand':
    wmax = r.choice([10, 1000, BIG])
    link_tree(nodes, wmax)
    extra(nodes, m - len(edges), wmax)
elif mode == 'ties':
    link_tree(nodes, 3)
    extra(nodes, m - len(edges), 3)
elif mode == 'chain':
    order = [start] + [v for v in nodes if v not in (start, target)] + [target]
    r.shuffle(order[1:-1])
    pos = [0] * n
    w = [r.randint(1, 1000) for _ in range(n - 1)]
    for i in range(n - 1):
        edges.append((order[i], order[i + 1], w[i]))
    pref = [0]
    for x in w:
        pref.append(pref[-1] + x)
    while len(edges) < m:
        i = r.randrange(n - 1)
        j = min(n - 1, i + r.randint(2, 6))
        same = r.random() < 0.6
        edges.append((order[i], order[j], pref[j] - pref[i] + (0 if same else r.randint(1, 50))))
elif mode == 'layers':
    width = max(1, r.randint(1, 4) if n < 50 else r.randint(1, 30))
    middle = [v for v in nodes if v not in (start, target)]
    r.shuffle(middle)
    layers = [[start]]
    i = 0
    while i < len(middle):
        size = 1 if r.random() < 0.3 else r.randint(1, width)
        layers.append(middle[i:i + size])
        i += size
    layers.append([target])
    for a, b in zip(layers, layers[1:]):
        for v in b:
            edges.append((r.choice(a), v, 7))
    while len(edges) < m:
        li = r.randrange(len(layers) - 1)
        edges.append((r.choice(layers[li]), r.choice(layers[li + 1]), 7 if r.random() < 0.8 else r.randint(8, 20)))
elif mode == 'bottle':
    middle = [v for v in nodes if v not in (start, target)]
    r.shuffle(middle)
    k = max(1, min(len(middle) // 3, r.randint(1, 5)))
    necks, rest = middle[:k], middle[k:]
    left, right = [start] + rest[:len(rest) // 2], rest[len(rest) // 2:] + [target]
    wmax = r.choice([5, 1000])
    link_tree(left, wmax)
    link_tree(right, wmax)
    prev = left
    for x in necks:
        edges.append((r.choice(prev), x, r.randint(1, wmax)))
        prev = [x]
    edges.append((necks[-1], r.choice(right), r.randint(1, wmax)))
    extra(left, (m - len(edges)) // 2, wmax)
    extra(right, m - len(edges), wmax)
elif mode == 'tree':
    link_tree(nodes, r.choice([5, BIG]))
else:
    raise SystemExit('mode?')

names = list(range(2, n))
r.shuffle(names)
label = {start: 1, target: n}
for v, name in zip([v for v in nodes if v not in (start, target)], names):
    label[v] = name
out = [(label[u], label[v], c) for u, v, c in edges[:max(m, n - 1)]]
r.shuffle(out)
print(n, len(out))
print('\n'.join('%d %d %d' % e for e in out))
