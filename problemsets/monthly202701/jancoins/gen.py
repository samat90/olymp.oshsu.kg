"""gen.py T maxN maxK mode seed: mode 0 random, 1 small bases (2..10), 2 n = k^p - 1 (all digits maximal),
3 n = k^p or k > n, 4 k is near sqrt(n) or near n, 5 the largest n with digit k - 1 everywhere it fits"""
import random
import sys

T, N, K, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 5531 + mode * 17 + N % 1009)
K = max(2, K)


def power_below(k, limit):
    p = 1
    while p * k <= limit:
        p *= k
    return p


rows = []
for i in range(T):
    n = random.randint(1, N) if i else N
    k = random.randint(2, K)
    if mode == 1:
        k = random.randint(2, min(K, 10))
    elif mode == 2:
        k = random.randint(2, min(K, random.choice([3, 10, 100, 10 ** 6, K])))
        p = power_below(k, N + 1)
        n = p - 1 if p > 1 else 1
        if random.random() < 0.3:
            n = random.randint(1, max(1, n))
            n = n - n % k + (k - 1) if n - n % k + (k - 1) <= N else n
    elif mode == 3:
        if random.random() < 0.5:
            k = random.randint(2, min(K, random.choice([3, 7, 1000, K])))
            n = power_below(k, N)
        else:
            n = random.randint(1, max(1, min(N, K - 1)))
            k = random.randint(n + 1, max(n + 1, K)) if n + 1 <= K else K
    elif mode == 4:
        n = random.randint(max(1, N // 2), N)
        r = int(n ** 0.5)
        k = max(2, min(K, random.choice([r - 1, r, r + 1, n, n - 1, n + 1, n // 2 + 1])))
    elif mode == 5:
        k = random.randint(2, min(K, random.choice([2, 3, 10, 1000, K])))
        n = N - N % k + (k - 1)
        if n > N:
            n -= k
        n = max(1, n)
    rows.append('%d %d' % (n, k))
print(T)
print('\n'.join(rows))
