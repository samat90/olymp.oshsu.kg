import random
import sys
# gen.py n maxlen mode seed
#   rand   lengths uniform in [1, maxlen]
#   small  lengths in [1, 80] (the irregular part of the table)
#   mixed  half small, half up to maxlen
#   lose   random rows, then one more row that makes the xor zero (answer 0)
#   single one row of length maxlen - random(0..30)
#   same   all rows equal (pairs cancel)
n, maxlen, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)
T = 200
G = [0] * (T + 1)
for k in range(1, T + 1):
    s = {G[a] ^ G[k - 1 - a] for a in range(k)} | {G[a] ^ G[k - 2 - a] for a in range(k - 1)}
    m = 0
    while m in s:
        m += 1
    G[k] = m


def g(x):
    return G[x] if x <= T else G[T - 11 + (x - (T - 11)) % 12]


if mode == 'rand':
    a = [r.randint(1, maxlen) for _ in range(n)]
elif mode == 'small':
    a = [r.randint(1, min(80, maxlen)) for _ in range(n)]
elif mode == 'mixed':
    a = [r.randint(1, min(80, maxlen)) if r.random() < 0.5 else r.randint(1, maxlen) for _ in range(n)]
elif mode == 'single':
    a = [max(1, maxlen - r.randint(0, 30))]
elif mode == 'same':
    a = [r.randint(1, maxlen)] * n
elif mode == 'lose':
    a = [r.randint(1, maxlen) for _ in range(n - 1)]
    X = 0
    for x in a:
        X ^= g(x)
    good = [y for y in range(max(1, maxlen - 400), maxlen + 1) if g(y) == X]
    if X == 0 and r.random() < 0.5:
        good = []   # sometimes no extra row is needed at all
    if good:
        a.append(r.choice(good))
    elif X:
        a = a + a[:]                        # a value missing near maxlen: pairs cancel
    if not a:
        y = r.randint(1, maxlen)
        a = [y, y]
    r.shuffle(a)
else:
    raise SystemExit('mode?')
print(len(a))
print(*a)
