"""gen.py q maxR mode seed: mode 0 random segments, 1 short segments, 2 single numbers l = r (squares and cubes
of primes, products of two primes and others), 3 the whole range [1, maxR], 4 segments around the largest numbers"""
import random
import sys

q, R, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 4093 + mode * 29 + R % 1019)
small_primes = [p for p in range(2, 4000) if all(p % d for d in range(2, int(p ** 0.5) + 1))]


def special():
    p = random.choice(small_primes)
    c = random.choice([p * p, p ** 3, p * random.choice(small_primes), p ** 4, p * p * random.choice(small_primes),
                       random.randint(1, R)])
    return c if c <= R else random.randint(1, R)


rows = []
for i in range(q):
    l, r = sorted((random.randint(1, R), random.randint(1, R)))
    if mode == 1:
        l = random.randint(1, R)
        r = min(R, l + random.randint(0, 50))
    elif mode == 2:
        l = r = special()
        if random.random() < 0.3:
            r = min(R, l + random.randint(0, 3))
    elif mode == 3:
        l, r = (1, R) if random.random() < 0.7 else (random.randint(1, 10), R - random.randint(0, 10))
    elif mode == 4:
        r = R - random.randint(0, 1000)
        l = max(1, r - random.randint(0, 10 ** random.randint(0, 6)))
    r = max(1, min(R, r))
    l = max(1, min(l, r))
    rows.append('%d %d' % (l, r))
print(q)
print('\n'.join(rows))
