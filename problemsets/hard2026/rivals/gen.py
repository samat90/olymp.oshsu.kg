import random
import sys
# gen.py n q mode seed
#   rand    random adds and removals
#   tree    edges of a random tree with a few chords that come and go (often bipartite)
#   cycle   one big cycle that is closed and opened: parity flips with odd/even length
#   dense   few vertices, many edges, removals of old edges
#   grid    bipartite grid edges plus rare diagonal (odd) edges
#   stay    only additions, nothing removed
#   half    about n / 2 edges at any time
n, q, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
present = set()
order = []
ops = []


def norm(u, v):
    return (u, v) if u < v else (v, u)


def add(e):
    present.add(e)
    order.append(e)
    ops.append('+ %d %d' % e)


def rem(e):
    present.discard(e)
    ops.append('- %d %d' % e)


def rand_present():
    while True:
        e = order[r.randrange(len(order))]
        if e in present:
            return e
        order.remove(e) if len(order) < 50 else None


def pick_new(cand):
    for _ in range(50):
        e = cand()
        if e[0] != e[1] and e not in present:
            return e
    return None


if mode == 'tree':
    base = [norm(i, r.randint(1, i - 1)) for i in range(2, n + 1)]
    r.shuffle(base)
if mode == 'grid':
    w = max(1, int(n ** 0.5))
while len(ops) < q:
    left = q - len(ops)
    if mode == 'cycle':
        L = n if n % 2 == 1 or r.random() < 0.5 else n - 1
        path = [norm(i, i + 1) for i in range(1, L)] + [norm(L, 1)]
        for e in path:
            if len(ops) >= q:
                break
            if e not in present:
                add(e)
        while len(ops) < q and present:
            e = path[r.randrange(len(path))]
            if e not in present:
                add(e)
                continue
            rem(e)
            if r.random() < 0.6 and len(ops) < q:
                add(e)
            if r.random() < 0.002:
                break
        continue
    if mode == 'half':  # about n / 2 edges: odd cycles appear and disappear all the time
        want_add = (not present) or len(present) < n // 2 or r.random() < 0.3
        if len(present) > n // 2 + 5:
            want_add = False
    else:
        want_add = (not present) or mode == 'stay' or r.random() < (0.62 if mode != 'dense' else 0.5)
    e = None
    if want_add:
        if mode == 'tree' and base and r.random() < 0.9:
            e = base.pop()
            if e in present:
                e = None
        elif mode == 'grid':
            def cand():
                x = r.randint(1, n)
                if r.random() < 0.03:
                    y = x + w + 1
                else:
                    y = x + 1 if r.random() < 0.5 else x + w
                if y > n or (y == x + 1 and x % w == 0):
                    return (1, 1)
                return norm(x, y)
            e = pick_new(cand)
        else:
            e = pick_new(lambda: norm(r.randint(1, n), r.randint(1, n)))
        if e is not None:
            add(e)
            continue
    if present and mode != 'stay':
        rem(r.choice(list(present)) if len(present) < 2000 else rand_present())
    elif e is None:
        e = pick_new(lambda: norm(r.randint(1, n), r.randint(1, n)))
        if e is None:
            break
        add(e)
print(n, len(ops))
print('\n'.join(ops))
