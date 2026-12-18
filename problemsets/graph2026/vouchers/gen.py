import random
import sys
# gen.py n m k mode seed   (n and m are upper bounds)
#   rand    a random tree plus random roads, prices up to 1e9
#   cheap   the same with prices 1..10 (many equal routes)
#   trap    a short route with a few very expensive roads against a long cheap one; vouchers decide
#   grid    a grid with random prices
#   cut     town n cannot be reached (answer -1)
#   line    a chain of towns with doubled roads and short cuts
#   dense   few towns, many roads (several roads between the same towns)
n, m, k, mode, seed = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
r = random.Random(seed)
BIG = 10 ** 9
edges = []


def price(top=BIG):
    return r.randint(1, top)


def tree(nodes, top=BIG):
    for i in range(1, len(nodes)):
        edges.append((nodes[i], nodes[r.randrange(max(0, i - 3), i) if r.random() < 0.5 else r.randrange(i)], price(top)))


def fill(nodes, count, top=BIG):
    nodes = list(nodes)
    for _ in range(count):
        a, b = r.choice(nodes), r.choice(nodes)
        if a != b:
            edges.append((a, b, price(top)))


start = 0
if mode in ('rand', 'cheap'):
    top = BIG if mode == 'rand' else 10
    tree(list(range(n)), top)
    fill(range(n), m - len(edges), top)
    size, target = n, n - 1
elif mode == 'trap':
    # short route: about 2k+2 roads, k+1 of them expensive; long route: cheap roads, total a bit above
    short = min(n // 3, 2 * k + 2)
    a = [start] + list(range(1, short)) + [None]
    used = short
    long_len = min(n - used - 1, max(short + 1, (n - used) // 2))
    b = [start] + list(range(used, used + long_len - 1)) + [None]
    used += long_len - 1
    target = used
    used += 1
    a[-1] = b[-1] = target
    heavy = set(r.sample(range(len(a) - 1), min(len(a) - 1, max(1, k))))
    for i in range(len(a) - 1):
        edges.append((a[i], a[i + 1], r.randint(BIG // 2, BIG) if i in heavy else r.randint(1, 1000)))
    per = max(1, (BIG // 2) // max(1, len(b) - 1) + r.randint(0, 3))
    for i in range(len(b) - 1):
        edges.append((b[i], b[i + 1], per + r.randint(0, 2)))
    rest = list(range(used, n))   # side towns hang from the start only, so they make no short cuts
    if rest:
        tree([start] + rest)
        fill(rest, m - len(edges))
    size = n
elif mode == 'grid':
    cols = r.randint(2, max(2, min(300, n // 2)))
    rows = max(1, min(n // cols, (m + cols) // (2 * cols)))
    while rows * (cols - 1) + (rows - 1) * cols > m:
        rows -= 1
    for i in range(rows):
        for j in range(cols):
            if j + 1 < cols:
                edges.append((i * cols + j, i * cols + j + 1, price()))
            if i + 1 < rows:
                edges.append((i * cols + j, (i + 1) * cols + j, price()))
    size, target = rows * cols, rows * cols - 1
elif mode == 'cut':
    half = r.randint(1, n - 1)
    tree(list(range(half)))
    tree(list(range(half, n)))
    fill(range(half), (m - len(edges)) // 2)
    fill(range(half, n), m - len(edges))
    size, target = n, n - 1
elif mode == 'line':
    for v in range(1, n):
        edges.append((v - 1, v, price()))
    while len(edges) < m:
        a = r.randrange(n - 1)
        edges.append((a, min(n - 1, a + r.randint(1, 3)), price()))
    size, target = n, n - 1
elif mode == 'dense':
    tree(list(range(n)))
    fill(range(n), m - len(edges))
    size, target = n, n - 1
else:
    raise SystemExit('mode?')
edges = edges[:m]
assert 2 <= size <= n and len(edges) >= 1 and target != start and target < size

others = [v for v in range(size) if v not in (start, target)]
names = list(range(2, size))
r.shuffle(names)
label = {start: 1, target: size}
for v, name in zip(others, names):
    label[v] = name
out = [(label[u], label[v], w) if r.random() < 0.5 else (label[v], label[u], w) for u, v, w in edges]
r.shuffle(out)
print(size, len(out), k)
print('\n'.join('%d %d %d' % e for e in out))
