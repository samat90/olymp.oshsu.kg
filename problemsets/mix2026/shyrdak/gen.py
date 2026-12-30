import random
import string
import sys
# gen.py n k letters mode seed   (k = 0: random 1..n; letters: alphabet size)
#   rand   random row
#   near   a periodic row with a few letters spoiled
#   ties   every class has two letters equally often (the smaller one must be kept)
#   blocks a row with another period, so most classes are mixed
n, k, letters, mode, seed = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
r = random.Random(seed)
if k == 0:
    k = r.randint(1, n)
alpha = r.sample(string.ascii_lowercase, letters)
if mode == 'rand':
    s = [r.choice(alpha) for _ in range(n)]
elif mode == 'near':
    head = [r.choice(alpha) for _ in range(k)]
    s = [head[i % k] for i in range(n)]
    for _ in range(max(1, n // 20)):
        s[r.randrange(n)] = r.choice(alpha)
elif mode == 'ties':
    s = [''] * n
    for c in range(k):
        pos = list(range(c, n, k))
        a, b = r.sample(alpha, 2) if letters > 1 else (alpha[0], alpha[0])
        half = len(pos) // 2
        vals = [a] * half + [b] * half + ([r.choice(alpha)] if len(pos) % 2 else [])
        r.shuffle(vals)
        for p, v in zip(pos, vals):
            s[p] = v
elif mode == 'blocks':
    p = r.randint(1, max(1, 2 * k + 1))
    head = [r.choice(alpha) for _ in range(p)]
    s = [head[i % p] for i in range(n)]
else:
    raise SystemExit('mode?')
print(n, k)
print(''.join(s))
