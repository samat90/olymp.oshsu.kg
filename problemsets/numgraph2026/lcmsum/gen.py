import random
import sys
# gen.py n maxa mode seed
#   rand     intervals from 1 to maxa
#   divs     intervals are divisors of one number with many divisors (big gcd)
#   primes   mostly prime intervals (gcd 1, huge lcm)
#   same     few different intervals, many repeats
#   max      intervals close to maxa
n, maxa, mode, seed = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
r = random.Random(seed)


def divisors(x):
    out = []
    i = 1
    while i * i <= x:
        if x % i == 0:
            out.append(i)
            if i * i != x:
                out.append(x // i)
        i += 1
    return out


if mode == 'rand':
    a = [r.randint(1, maxa) for _ in range(n)]
elif mode == 'divs':
    best = max(range(max(1, maxa - 2000), maxa + 1), key=lambda x: len(divisors(x)))
    if maxa >= 720720:
        best = 720720
    ds = divisors(best)
    a = [r.choice(ds) for _ in range(n)]
elif mode == 'primes':
    sieve = bytearray([1]) * (maxa + 1)
    sieve[0] = 0
    if maxa >= 1:
        sieve[1] = 0
    for i in range(2, int(maxa ** 0.5) + 1):
        if sieve[i]:
            sieve[i * i::i] = bytearray(len(range(i * i, maxa + 1, i)))
    ps = [i for i in range(maxa + 1) if sieve[i]] or [1]
    a = [r.choice(ps) if r.random() < 0.9 else r.randint(1, maxa) for _ in range(n)]
elif mode == 'same':
    pool = [r.randint(1, maxa) for _ in range(r.randint(1, 5))]
    a = [r.choice(pool) for _ in range(n)]
elif mode == 'max':
    a = [r.randint(max(1, maxa - 1000), maxa) for _ in range(n)]
else:
    raise SystemExit('mode?')
print(n)
print(*a)
