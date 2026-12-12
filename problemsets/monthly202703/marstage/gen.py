"""gen.py n maxT d mode seed: mode 0 random, 1 one long show starting first and many short ones,
2 short shows each overlapping two longer neighbours (shortest-first fails), 3 nested shows,
4 shows touching end to start (s of the next = e + d exactly or one minute less), 5 all shows equal,
6 chains of disjoint shows with many duplicates, 7 short shows d apart and long shows ending late"""
import random
import sys

n, T, d, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 7717 + n * 11 + mode * 5 + d % 1000)
T = max(T, 2)


def rnd_show(maxlen):
    ln = random.randint(1, max(1, min(maxlen, T)))
    s = random.randint(0, T - ln)
    return s, s + ln


shows = []
if mode == 0:
    shows = [rnd_show(random.choice([T // 50 + 1, T // 5 + 1, T])) for _ in range(n)]
elif mode == 1:
    shows = [(0, T)] + [rnd_show(max(1, T // n * 3)) for _ in range(n - 1)]
elif mode == 2:
    while len(shows) < n:
        x = random.randint(0, max(0, T - 30 - 2 * d))
        a = (x, x + 10)
        b = (x + 10 + d, x + 20 + d)
        c = (x + 9, x + 11 + d)
        for s in (a, b, c):
            shows.append(s)
    shows = shows[:n]
elif mode == 3:
    for i in range(n):
        c = T // 2
        h = random.randint(1, max(1, T // 2))
        shows.append((max(0, c - h), c + h))
elif mode == 4:
    t = 0
    for i in range(n):
        ln = random.randint(1, 5)
        shows.append((t, t + ln))
        t = t + ln + d - random.randint(0, 1)
        t = max(t, shows[-1][0] + 1)
elif mode == 5:
    s = rnd_show(T)
    shows = [s] * n
elif mode == 6:
    base = []
    t = 0
    while len(base) < max(1, n // 4):
        ln = random.randint(1, max(1, T // max(1, n)))
        base.append((t, t + ln))
        t += ln + d + random.randint(0, 3)
    shows = [random.choice(base) for _ in range(n)]
else:
    t = 0
    for i in range(n):
        if i % 2 == 0:
            shows.append((t, t + 1))
            t += 1 + d
        else:
            s = random.randint(0, max(0, t))
            shows.append((s, t + d + random.randint(1, 5)))
random.shuffle(shows)
assert len(shows) == n and all(0 <= s < e <= 10 ** 9 for s, e in shows)
print(n, d)
print('\n'.join('%d %d' % s for s in shows))
