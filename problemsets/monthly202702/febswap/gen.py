"""gen.py n k mode seed: strings of length n over the first k letters.
mode 0 s is a random shuffle of t, 1 s is t reversed, 2 impossible: one letter of the shuffle replaced,
3 s equals t, 4 one letter only, 5 t = a..ab..b and s = b..ba..a (the largest answer),
6 s is t after a few random swaps of neighbours, 7 impossible: same letters but different counts"""
import random
import sys

n, k, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 8111 + n * 5 + k * 31 + mode)
alpha = 'abcdefghijklmnopqrstuvwxyz'[:k]
t = [random.choice(alpha) for _ in range(n)]
if mode == 0:
    s = t[:]
    random.shuffle(s)
elif mode == 1:
    s = t[::-1]
elif mode == 2:
    s = t[:]
    random.shuffle(s)
    i = random.randrange(n)
    s[i] = random.choice([c for c in 'abcdefghijklmnopqrstuvwxyz' if c != s[i]])
elif mode == 3:
    s = t[:]
elif mode == 4:
    c = random.choice(alpha)
    t = [c] * n
    s = t[:]
elif mode == 5:
    h = n // 2
    t = ['a'] * h + ['b'] * (n - h)
    s = ['b'] * (n - h) + ['a'] * h
elif mode == 6:
    s = t[:]
    for _ in range(random.randint(1, max(1, n // 10))):
        i = random.randrange(max(1, n - 1))
        if i + 1 < n:
            s[i], s[i + 1] = s[i + 1], s[i]
else:
    if n < 2:
        t = ['a']
        s = ['b']
    else:
        t = ['a'] * (n // 2) + ['b'] * (n - n // 2)
        random.shuffle(t)
        s = t[:]
        i = s.index('a') if 'a' in s else 0
        s[i] = 'b' if s[i] == 'a' else 'a'
        random.shuffle(s)
print(''.join(s))
print(''.join(t))
