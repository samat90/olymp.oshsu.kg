"""gen.py n m mode seed: mode 0 random kinds, few needed kinds with small counts; 1 large counts of one or two kinds;
2 every kind needed once (m large, often impossible); 3 impossible: one count exceeds the supply;
4 a few needed kinds, each met only one to three times, so the answer is a long window; 5 several shortest windows (periodic row);
6 needed kinds only at both ends of the row"""
import random
import sys

n, m, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 2711 + mode * 23 + n + m)
t = [random.randint(1, m) for _ in range(n)]
c = [0] * (m + 1)
if mode == 0:
    for j in random.sample(range(1, m + 1), random.randint(1, min(m, 5))):
        c[j] = random.randint(1, 3)
elif mode == 1:
    for j in random.sample(range(1, m + 1), min(m, random.randint(1, 2))):
        c[j] = max(1, t.count(j) // random.randint(2, 4))
elif mode == 2:
    t = [random.randint(1, m) for _ in range(n)]
    if random.random() < 0.5:
        t = [random.randint(1, max(1, m // 2)) for _ in range(n)]
    for j in range(1, m + 1):
        if t.count(j) if n * m <= 10 ** 6 else True:
            c[j] = 1
    if n * m > 10 ** 6:
        present = set(t)
        c = [0] + [1 if j in present else 0 for j in range(1, m + 1)]
elif mode == 3:
    for j in random.sample(range(1, m + 1), min(m, random.randint(1, 4))):
        c[j] = random.randint(1, 3)
    j = random.randint(1, m)
    c[j] = min(n, sum(1 for x in t if x == j) + 1)
elif mode == 4:
    if m >= 3:
        s = random.randint(2, min(m - 1, 10))
        need = random.sample(range(1, m + 1), s)
        other = [j for j in range(1, m + 1) if j not in set(need)] if m <= 100 else None
        def pick():
            while True:
                x = random.choice(other) if other else random.randint(1, m)
                if x not in need:
                    return x
        t = [pick() for _ in range(n)]
        for j in need:
            for _ in range(random.randint(1, 3)):
                t[random.randrange(n)] = j
            c[j] = 1
        for j in need:
            if j not in t:
                t[random.randrange(n)] = j
        c = [0] * (m + 1)
        present = set(t)
        for j in need:
            if j in present:
                c[j] = 1
    else:
        c[t[0]] = 1
elif mode == 5:
    p = random.randint(1, min(m, max(1, n // 4)))
    pattern = random.sample(range(1, m + 1), p)
    t = [pattern[i % p] for i in range(n)]
    c = [0] * (m + 1)
    for j in pattern:
        c[j] = random.randint(1, 2)
elif mode == 6:
    if m >= 3 and n >= 4:
        a, b = random.sample(range(1, m + 1), 2)
        t = [x if x not in (a, b) else random.choice([y for y in (1, 2, 3) if y not in (a, b)]) for x in t]
        t[0], t[-1] = a, b
        c[a] = c[b] = 1
    else:
        c[t[0]] = 1
if sum(c) == 0:
    c[t[0]] = 1
print(n, m)
print(' '.join(map(str, t)))
print(' '.join(map(str, c[1:m + 1])))
