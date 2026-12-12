"""gen.py n mode seed: mode 0 random letters, 1 vowel with probability 1/2, 2 vowels and consonants alternate,
3 only consonants, 4 only vowels, 5 consonants then the same number of vowels, 6 mostly consonants with a short
balanced piece, 7 vowel with probability 0.45 (long drift), 8 pairs vc, cv, vv, cc in random order"""
import random
import sys

n, mode, seed = (int(x) for x in sys.argv[1:4])
random.seed(seed * 5153 + n * 11 + mode)
V = 'aeiou'
C = 'bcdfghjklmnpqrstvwxyz'


def v():
    return random.choice(V)


def c():
    return random.choice(C)


if mode == 0:
    s = [random.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(n)]
elif mode == 1:
    s = [v() if random.random() < 0.5 else c() for _ in range(n)]
elif mode == 2:
    first = random.random() < 0.5
    s = [v() if (i % 2 == 0) == first else c() for i in range(n)]
elif mode == 3:
    s = [c() for _ in range(n)]
elif mode == 4:
    s = [v() for _ in range(n)]
elif mode == 5:
    h = n // 2
    s = [c() for _ in range(h)] + [v() for _ in range(n - h)]
elif mode == 6:
    s = [c() for _ in range(n)]
    p = random.randint(0, max(0, n - 4))
    for i in range(p, min(n, p + 4), 2):
        s[i] = v()
elif mode == 7:
    s = [v() if random.random() < 0.45 else c() for _ in range(n)]
else:
    s = []
    while len(s) < n:
        s += random.choice([[v(), c()], [c(), v()], [v(), v()], [c(), c()]])
    s = s[:n]
print(''.join(s))
