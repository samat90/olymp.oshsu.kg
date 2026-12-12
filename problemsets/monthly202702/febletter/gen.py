"""gen.py n k mode seed: mode 0 random over the first k letters (a random set of k letters),
1 one letter much more often than the others, 2 the whole string is one letter, 3 every letter of the set the same
number of times (tie, the answer is the smallest letter), 4 tie between two letters where the larger letter comes
first in the string, 5 letters in descending order z..a, each used n / 26 times (tie)"""
import random
import sys

n, k, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 4421 + n * 7 + k * 101 + mode)
alpha = 'abcdefghijklmnopqrstuvwxyz'
letters = random.sample(alpha, min(k, 26))
if mode == 0:
    s = [random.choice(letters) for _ in range(n)]
elif mode == 1:
    main = random.choice(letters)
    s = [main if random.random() < 0.3 else random.choice(letters) for _ in range(n)]
elif mode == 2:
    s = [random.choice(alpha)] * n
elif mode == 3:
    s = [letters[i % len(letters)] for i in range(n)]
    random.shuffle(s)
elif mode == 4:
    pool = letters if len(letters) >= 3 else alpha
    a, b = sorted(random.sample(pool, 2))
    others = [c for c in pool if c not in (a, b)]
    big = max(1, n // 3)
    rest = max(0, n - 2 * big)
    body = [a] * big + [b] * (big - 1) + [others[i % len(others)] for i in range(rest)]
    random.shuffle(body)
    s = ([b] + body)[:n]
else:
    per = max(1, n // 26)
    s = []
    for c in reversed(alpha):
        s += [c] * per
    s = s[:n]
print(''.join(s))
