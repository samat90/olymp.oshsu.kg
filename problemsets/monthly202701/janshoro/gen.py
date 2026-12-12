"""gen.py maxN maxK mode seed: mode 0 random, 1 k = 2, 2 k > n (no exchange at all), 3 n = maxN,
4 n is a multiple of k or one more than a multiple of k - 1, 5 n = maxN and k = 2, 6 k = n"""
import random
import sys

N, K, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 9173 + mode * 11 + N % 997)
K = max(2, K)
n = random.randint(1, N)
k = random.randint(2, K)
if mode == 1:
    k = 2
elif mode == 2:
    n = random.randint(1, max(1, min(N, K - 1)))
    k = random.randint(n + 1, max(n + 1, K))
elif mode == 3:
    n = N
elif mode == 4:
    t = random.randint(1, max(1, N // k))
    n = k * t if random.random() < 0.5 else (k - 1) * t + 1
    n = max(1, min(N, n))
elif mode == 5:
    n, k = N, 2
elif mode == 6:
    n = random.randint(max(2, N // 2), max(2, N))
    k = n
print(n, k)
