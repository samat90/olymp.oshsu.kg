import random
import sys
# gen.py n m mode seed   (n and m are upper bounds; every test has at most n crossings and m roads)
#   rand      a random tree plus random roads
#   sparse    random roads only (1 and n may be in different parts)
#   layers    1 -> layer -> layer -> ... -> n, every crossing joined to the whole next layer (huge counts)
#   diamonds  a chain of stages of width 1..3 between joints (the count multiplies at every stage)
#   grid      a narrow grid, 1 and n in opposite corners
#   tree      a random tree (one route)
#   cut       n lies in another part of the city (answer -1)
#   line      a long path with short cuts
n, m, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
edges = set()


def add(u, v):
    if u != v and (u, v) not in edges and (v, u) not in edges:
        edges.add((u, v))


def fill(nodes, count):
    nodes = list(nodes)
    limit = len(nodes) * (len(nodes) - 1) // 2
    goal = min(len(edges) + count, len(edges) + limit)
    tries = 0
    while len(edges) < goal and tries < 30 * count + 100 and len(nodes) > 1:
        add(r.choice(nodes), r.choice(nodes))
        tries += 1


def tree(nodes):
    for i in range(1, len(nodes)):
        add(nodes[i], nodes[r.randrange(i)])


def leaves(used):
    """Dead-end streets on the remaining crossings, as many as the road budget allows."""
    total = used
    while total < n and len(edges) < m:
        add(total, r.randrange(total))
        total += 1
    return total


start = 0
if mode == 'rand':
    tree(list(range(n)))
    fill(range(n), m - len(edges))
    size, target = n, n - 1
elif mode == 'sparse':
    fill(range(n), m)
    size, target = n, n - 1
elif mode == 'layers':
    width = r.randint(2, 6) if n >= 14 and m >= 60 else 2
    layers = max(1, min((n - 2) // width, (m - 2 * width) // (width * width) + 1))
    used, prev = 1, [start]
    for _ in range(layers):
        cur = list(range(used, used + width))
        used += width
        for a in prev:
            for b in cur:
                add(a, b)
        prev = cur
    target = used
    for a in prev:
        add(a, target)
    size = leaves(used + 1)
elif mode == 'diamonds':
    used, joint = 1, start
    while True:
        w = r.choice([1, 2, 2, 3])
        if used + w + 1 > n - 1 or len(edges) + 2 * w > m - 2:
            break
        mid = list(range(used, used + w))
        nxt = used + w
        for v in mid:
            add(joint, v)
            add(v, nxt)
        used, joint = nxt + 1, nxt
    target = joint
    size = leaves(used)
elif mode == 'grid':
    cols = r.randint(2, max(2, min(300, n // 2)))
    rows = max(1, min(n // cols, (m + cols) // (2 * cols)))
    while rows * (cols - 1) + (rows - 1) * cols > m:
        rows -= 1
    for i in range(rows):
        for j in range(cols):
            if j + 1 < cols:
                add(i * cols + j, i * cols + j + 1)
            if i + 1 < rows:
                add(i * cols + j, (i + 1) * cols + j)
    target = rows * cols - 1
    size = leaves(rows * cols)
elif mode == 'tree':
    for v in range(1, n):
        add(v, r.randrange(max(0, v - 5), v) if r.random() < 0.7 else r.randrange(v))
    size, target = n, n - 1
elif mode == 'cut':
    half = r.randint(1, n - 1)
    tree(list(range(half)))
    tree(list(range(half, n)))
    fill(range(half), (m - len(edges)) // 2)
    fill(range(half, n), m - len(edges))
    size, target = n, n - 1
elif mode == 'line':
    for v in range(1, n):
        add(v - 1, v)
    extra = min(m - (n - 1), n)
    for _ in range(extra):
        a = r.randrange(n)
        add(a, min(n - 1, a + r.randint(2, 4)))
    size, target = n, n - 1
else:
    raise SystemExit('mode?')
assert 2 <= size <= n and len(edges) <= m and target != start and target < size

# relabel: the start becomes 1, the target becomes size, the rest are shuffled
others = [v for v in range(size) if v not in (start, target)]
names = list(range(2, size))
r.shuffle(names)
label = {start: 1, target: size}
for v, name in zip(others, names):
    label[v] = name
out = [(label[u], label[v]) if r.random() < 0.5 else (label[v], label[u]) for u, v in edges]
r.shuffle(out)
print(size, len(out))
if out:
    print('\n'.join('%d %d' % e for e in out))
