"""gen.py n m k mode seed: mode 0 random roads, 1 one long path with posts only near one end,
2 random tree, 3 several separate parts, some without any post, 4 every village has a post,
5 grid of villages, 6 long chains hanging from one centre, 7 repeated roads between the same villages"""
import random
import sys

n, m, k, mode, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 7177 + n * 3 + m * 5 + mode)
k = max(1, min(k, n))
edges = []
perm = list(range(1, n + 1))
rnd.shuffle(perm)


def rand_edge(lo, hi):
    a = rnd.randint(lo, hi)
    b = rnd.randint(lo, hi - 1)
    if b >= a:
        b += 1
    return perm[a - 1], perm[b - 1]


posts = None
if n == 1:
    edges = []
elif mode == 0:
    edges = [rand_edge(1, n) for _ in range(m)]
elif mode == 1:
    edges = [(perm[i], perm[i + 1]) for i in range(n - 1)]
    posts = [perm[i] for i in range(min(k, n))]
elif mode == 2:
    edges = [(perm[i], perm[rnd.randint(max(0, i - 50), i - 1)]) for i in range(1, n)]
elif mode == 3:
    cuts = sorted(rnd.sample(range(2, n + 1), min(n - 1, 9))) if n > 2 else []
    bounds = [1] + cuts + [n + 1]
    parts = [(bounds[i], bounds[i + 1] - 1) for i in range(len(bounds) - 1)]
    per = max(1, m // len(parts))
    for lo, hi in parts:
        if hi > lo:
            for i in range(lo + 1, hi + 1):
                edges.append((perm[i - 1], perm[rnd.randint(lo, i - 1) - 1]))
            for _ in range(max(0, per - (hi - lo))):
                edges.append(rand_edge(lo, hi))
    lo, hi = parts[0]
    posts = [perm[i - 1] for i in rnd.sample(range(lo, hi + 1), min(k, hi - lo + 1))]
    if len(parts) > 2:
        lo, hi = parts[2]
        posts.append(perm[rnd.randint(lo, hi) - 1])
elif mode == 4:
    k = n
    edges = [rand_edge(1, n) for _ in range(m)]
elif mode == 5:
    w = max(1, int(n ** 0.5))
    for v in range(n):
        if v % w + 1 < w and v + 1 < n:
            edges.append((perm[v], perm[v + 1]))
        if v + w < n:
            edges.append((perm[v], perm[v + w]))
elif mode == 6:
    chains = max(1, min(n - 1, k * 3))
    centre = perm[0]
    last = [centre] * chains
    for i in range(1, n):
        c = (i - 1) % chains
        edges.append((last[c], perm[i]))
        last[c] = perm[i]
    posts = [centre]
elif mode == 7:
    base = [rand_edge(1, n) for _ in range(max(1, m // 10))]
    edges = [rnd.choice(base) for _ in range(m)]
edges = edges[:200000]
if posts is None:
    posts = rnd.sample(range(1, n + 1), k)
posts = list(dict.fromkeys(posts))
rnd.shuffle(edges)
out = ['%d %d %d' % (n, len(edges), len(posts)), ' '.join(map(str, posts))]
for a, b in edges:
    if rnd.random() < 0.5:
        a, b = b, a
    out.append('%d %d' % (a, b))
print('\n'.join(out))
