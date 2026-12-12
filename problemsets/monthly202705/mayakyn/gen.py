"""gen.py n m mode seed: mode 0 random pairs that can be split (hidden sides of different sizes),
1 as mode 0 plus one long odd cycle hidden inside, 2 completely random pairs, 3 one long chain,
4 many small stars (the larger side differs from component to component), 5 one even cycle, 6 one odd cycle,
7 no pairs, 8 forest of random trees with repeated pairs, 9 as mode 0 plus a single bad pair"""
import random
import sys

n, m, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 5807 + n * 11 + m * 3 + mode)
perm = list(range(1, n + 1))
rnd.shuffle(perm)
edges = []


def split_pairs(cnt):
    side = [0] * n
    frac = rnd.choice([0.2, 0.35, 0.5, 0.7])
    for i in range(n):
        side[i] = 1 if rnd.random() < frac else 0
    a = [i for i in range(n) if side[i] == 0]
    b = [i for i in range(n) if side[i] == 1]
    if not a or not b:
        return [], side
    return [(perm[rnd.choice(a)], perm[rnd.choice(b)]) for _ in range(cnt)], side


if n >= 2:
    if mode in (0, 1, 9):
        edges, side = split_pairs(m)
        if mode == 1 and n >= 3:
            length = rnd.choice([3, 5, 7, max(3, (n // 3) | 1)])
            length = min(length, n if n % 2 else n - 1)
            cyc = rnd.sample(perm, length)
            edges += [(cyc[i], cyc[(i + 1) % length]) for i in range(length)]
        if mode == 9 and edges:
            # join a vertex with the farthest vertex at an even distance from it: one long odd cycle appears
            adj = {}
            for a, b in edges:
                adj.setdefault(a, []).append(b)
                adj.setdefault(b, []).append(a)
            u = rnd.choice(edges)[0]
            dist = {u: 0}
            order = [u]
            for v in order:
                for w in adj[v]:
                    if w not in dist:
                        dist[w] = dist[v] + 1
                        order.append(w)
            far = [v for v in order if dist[v] % 2 == 0 and dist[v] >= 2]
            if far:
                top = max(dist[v] for v in far)
                edges.append((u, rnd.choice([v for v in far if dist[v] == top])))
    elif mode == 2:
        for _ in range(m):
            a, b = rnd.sample(perm, 2)
            edges.append((a, b))
    elif mode == 3:
        edges = [(perm[i], perm[i + 1]) for i in range(n - 1)]
    elif mode == 4:
        i = 0
        while i < n:
            size = rnd.randint(1, 8)
            centre = perm[i]
            for j in range(i + 1, min(n, i + size)):
                edges.append((centre, perm[j]))
            i += size
    elif mode == 5:
        length = n if n % 2 == 0 else n - 1
        edges = [(perm[i], perm[(i + 1) % length]) for i in range(length)] if length >= 2 else []
    elif mode == 6:
        length = n if n % 2 else n - 1
        if length >= 3:
            edges = [(perm[i], perm[(i + 1) % length]) for i in range(length)]
    elif mode == 8:
        for i in range(1, n):
            if rnd.random() < 0.9:
                edges.append((perm[i], perm[rnd.randint(0, i - 1)]))
        if edges:
            edges += [rnd.choice(edges) for _ in range(max(0, m - len(edges)))]
edges = edges[:200000]
rnd.shuffle(edges)
out = ['%d %d' % (n, len(edges))]
for a, b in edges:
    if rnd.random() < 0.5:
        a, b = b, a
    out.append('%d %d' % (a, b))
print('\n'.join(out))
