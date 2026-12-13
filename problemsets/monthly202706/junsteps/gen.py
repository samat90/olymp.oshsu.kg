"""gen.py n k mode seed: mode 0 random slippery steps, no two next to each other (when k allows), 1 slippery
steps in pairs (often no way up), 2 every other step slippery, 3 slippery steps spread evenly, 4 random slippery
steps that may stand next to each other"""
import random
import sys

n, k, mode, seed = (int(x) for x in sys.argv[1:5])
rnd = random.Random(seed * 7907 + n * 13 + k * 101 + mode)
k = min(k, n - 1)
if mode == 0 and k and n - 1 - (k - 1) >= k:
    # k positions out of n - k, shifted by their rank: no two of them are neighbours.
    bad = [p + i for i, p in enumerate(sorted(rnd.sample(range(1, n - k + 1), k)))]
elif mode in (0, 4):
    bad = rnd.sample(range(1, n), k) if k else []
elif mode == 1:
    bad = set()
    while len(bad) < k:
        b = rnd.randint(1, n - 1)
        bad.add(b)
        if b + 1 <= n - 1 and len(bad) < k:
            bad.add(b + 1)
    bad = list(bad)
elif mode == 2:
    bad = [i for i in range(1, n) if i % 2 == 1][:k]
else:
    step = max(1, (n - 1) // max(1, k)) if k else 1
    bad = sorted(set(min(n - 1, 1 + i * step + rnd.randint(0, max(0, step - 2))) for i in range(k)))
rnd.shuffle(bad)
print(n, len(bad))
print(' '.join(map(str, bad)))
