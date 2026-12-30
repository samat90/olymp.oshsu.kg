import random
import sys
# gen.py n m T K C mode seed: t_i <= T, k_i <= K, c_i <= C
#   rand   all values random within the bounds
#   one    one tandyr is much faster than the rest
#   same   all tandyrs equal
#   big    the largest values (answer near 2e18)
n, m, T, K, C, mode, seed = (int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]),
                             int(sys.argv[5]), sys.argv[6], int(sys.argv[7]))
r = random.Random(seed)
rows = []
if mode == 'rand':
    rows = [(r.randint(1, T), r.randint(1, K), r.randint(0, C)) for _ in range(n)]
elif mode == 'one':
    rows = [(r.randint(max(1, T // 2), T), r.randint(1, K), r.randint(C // 2, C)) for _ in range(n - 1)]
    rows.append((1, K, r.randint(0, max(0, C // 1000))))
    r.shuffle(rows)
elif mode == 'same':
    row = (r.randint(1, T), r.randint(1, K), r.randint(0, C))
    rows = [row] * n
elif mode == 'big':
    rows = [(T, 1, C) for _ in range(n)]
else:
    raise SystemExit('mode?')
print(n, m)
print('\n'.join('%d %d %d' % row for row in rows))
