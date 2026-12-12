"""gen.py n maxA mode seed: mode 0 random with random k, 1 k = 1, 2 k = n, 3 one very long stage among short ones,
4 all stages equal, 5 k near n / 2 with a few long stages, 6 the answer leaves days unused (huge first stage)"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 3343 + mode * 41 + n)
a = [random.randint(1, A) for _ in range(n)]
k = random.randint(1, n)
if mode == 1:
    k = 1
elif mode == 2:
    k = n
elif mode == 3:
    a = [random.randint(1, max(1, A // 1000)) for _ in range(n)]
    a[random.randrange(n)] = A
    k = random.randint(1, n)
elif mode == 4:
    v = random.randint(1, A)
    a = [v] * n
    k = random.randint(1, n)
elif mode == 5:
    a = [random.randint(1, max(1, A // 100)) for _ in range(n)]
    for _ in range(random.randint(1, 5)):
        a[random.randrange(n)] = random.randint(A // 2, A) if A > 1 else 1
    k = max(1, n // 2 + random.randint(-2, 2))
elif mode == 6:
    a = [random.randint(1, max(1, A // n)) for _ in range(n)]
    a[0] = A
    k = random.randint(max(1, n - 5), n)
print(n, k)
print(' '.join(map(str, a)))
