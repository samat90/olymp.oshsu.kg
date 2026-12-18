import random
import sys
# gen.py n m mode seed   (m is an upper bound)
#   rand     random one-way roads
#   dag      roads only go forward in a hidden order (every component is one village)
#   cycles   a chain of big cycles with roads forward between them
#   trap     a rich group reachable from 1 that cannot reach n, and a poorer way to n
#   unreach  village n cannot be reached (answer -1)
#   line     1 -> 2 -> ... -> n with some roads back (components of several villages)
#   zero     like rand, most villages sell nothing
n, m, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
BIG = 10 ** 9
edges = []
a = [r.randint(0, BIG) for _ in range(n)]


def chain_forward(nodes):
    for i in range(1, len(nodes)):
        edges.append((nodes[r.randrange(max(0, i - 4), i)], nodes[i]))


def forward(nodes, count):
    for _ in range(count):
        i, j = sorted(r.sample(range(len(nodes)), 2))
        edges.append((nodes[i], nodes[j]))


def anyway(nodes, count):
    nodes = list(nodes)
    for _ in range(count):
        u, v = r.choice(nodes), r.choice(nodes)
        if u != v:
            edges.append((u, v))


start, target = 0, n - 1
if mode in ('rand', 'zero'):
    chain_forward(list(range(n)))
    anyway(range(n), m - len(edges))
    if mode == 'zero':
        a = [r.randint(0, BIG) if r.random() < (0.05 if n > 100 else 0.3) else 0 for _ in range(n)]
elif mode == 'dag':
    nodes = list(range(n))
    chain_forward(nodes)
    forward(nodes, m - len(edges))
elif mode == 'cycles':
    count = r.randint(1, max(1, min(n // 2, 50)))
    cuts = sorted(r.sample(range(1, n), count - 1)) if count > 1 else []
    groups = [list(range(lo, hi)) for lo, hi in zip([0] + cuts, cuts + [n])]
    for g in groups:
        inner = g[:]
        r.shuffle(inner)
        if g[0] in inner:
            inner.remove(g[0])
        inner = [g[0]] + inner
        if len(inner) > 1:
            for i in range(len(inner)):
                edges.append((inner[i], inner[(i + 1) % len(inner)]))
    for i in range(1, len(groups)):   # each group is entered from one of the few groups before it
        edges.append((r.choice(groups[r.randrange(max(0, i - 3), i)]), r.choice(groups[i])))
    cross = min(m - len(edges), 2 * len(groups))
    for _ in range(cross):
        i, j = sorted(r.sample(range(len(groups)), 2)) if len(groups) > 1 else (0, 0)
        u, v = r.choice(groups[i]), r.choice(groups[j])
        if u != v:
            edges.append((u, v))
    big = [g for g in groups if len(g) > 1]
    while len(edges) < m and big:   # the rest stays inside the groups
        g = r.choice(big)
        u, v = r.sample(g, 2)
        edges.append((u, v))
elif mode == 'trap':
    # villages 0..t-1 lead to n (poor), villages t..n-2 form a rich group reachable from 0 that never returns
    t = max(2, n // 2)
    path = list(range(t)) + [target]
    rich = list(range(t, n - 1))
    for v in path:
        a[v] = r.randint(0, BIG // 1000)
    for v in rich:
        a[v] = r.randint(BIG // 2, BIG)
    chain_forward(path)
    if rich:
        chain_forward(rich)
        for i in range(len(rich)):
            edges.append((rich[i], rich[(i + 1) % len(rich)])) if len(rich) > 1 else None
        for _ in range(3):
            edges.append((r.choice(path[:-1]), r.choice(rich)))
    budget = m - len(edges)
    anyway(path, budget // 2)
    anyway(rich, budget - budget // 2) if len(rich) > 1 else None
elif mode == 'unreach':
    rest = list(range(n - 1))
    chain_forward(rest)
    anyway(rest, (m - len(edges)) * 4 // 5)
    for _ in range(min(5, m - len(edges))):
        edges.append((target, r.choice(rest)))
elif mode == 'line':
    for v in range(1, n):
        edges.append((v - 1, v))
    while len(edges) < m:
        v = r.randrange(1, n)
        edges.append((v, max(0, v - r.randint(1, 30))))
else:
    raise SystemExit('mode?')
edges = edges[:m]

others = [v for v in range(n) if v not in (start, target)]
names = list(range(2, n))
r.shuffle(names)
label = {start: 1, target: n}
for v, name in zip(others, names):
    label[v] = name
aa = [0] * n
for v in range(n):
    aa[label[v] - 1] = a[v]
out = [(label[u], label[v]) for u, v in edges]
r.shuffle(out)
print(n, len(out))
print(*aa)
if out:
    print('\n'.join('%d %d' % e for e in out))
