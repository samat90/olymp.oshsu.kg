import random
import sys
# gen.py n m mode seed
#   rand     random requests (contradiction comes early)
#   hidden   requests true for a hidden choice of stages, then at position about cut a random tail
#   chain    long implication chains a1 -> a2 -> ... and finally a contradiction deep inside
#   all      every request is true for a hidden choice (answer m)
#   self     many requests about one band twice ("a on 1 or a on 1"), forcing bands
n, m, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
hidden = [r.randint(1, 2) for _ in range(n + 1)]
reqs = []


def true_req():
    a, b = r.randint(1, n), r.randint(1, n)
    x, y = r.randint(1, 2), r.randint(1, 2)
    if r.random() < 0.5:
        x = hidden[a]
    else:
        y = hidden[b]
    if hidden[a] != x and hidden[b] != y:
        x = hidden[a]
    return (a, x, b, y)


def any_req():
    return (r.randint(1, n), r.randint(1, 2), r.randint(1, n), r.randint(1, 2))


if mode == 'rand':
    reqs = [any_req() for _ in range(m)]
elif mode in ('hidden', 'all'):
    cut = m if mode == 'all' else r.randint(m // 2, m)
    reqs = [true_req() for _ in range(cut)] + [any_req() for _ in range(m - cut)]
elif mode == 'chain':
    order = list(range(1, n + 1))
    r.shuffle(order)
    # (order[i] on s_i) forces (order[i+1] on s_{i+1}): request "order[i] on other(s_i) or order[i+1] on s_{i+1}"
    s = [r.randint(1, 2) for _ in range(n)]
    body = []
    for i in range(n - 1):
        body.append((order[i], 3 - s[i], order[i + 1], s[i + 1]))
    filler = [true_req() for _ in range(max(0, m - n - 1))]
    reqs = body + filler
    r.shuffle(reqs)
    k = r.randint(len(reqs) // 2, len(reqs)) if reqs else 0
    # order[0] must be on s_0 and the last band must not be on s_{n-1}: together impossible
    reqs.insert(min(k, len(reqs)), (order[0], s[0], order[0], s[0]))
    reqs.insert(min(k + r.randint(0, 5), len(reqs)), (order[-1], 3 - s[-1], order[-1], 3 - s[-1]))
    reqs = reqs[:m]
elif mode == 'self':
    for _ in range(m):
        if r.random() < 0.3:
            a = r.randint(1, n)
            x = hidden[a] if r.random() < 0.97 else 3 - hidden[a]
            reqs.append((a, x, a, x))
        else:
            reqs.append(true_req())
else:
    raise SystemExit('mode?')
print(n, len(reqs))
print('\n'.join('%d %d %d %d' % q for q in reqs))
