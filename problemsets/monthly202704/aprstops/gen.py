"""gen.py n maxA mode seed: mode 0 random k, 1 k = 1 or k = n(n+1)/2, 2 k near the middle, 3 all distances equal
(many equal sums), 4 tiny distances (huge ties), 5 one huge distance among small ones, 6 k just around n
(answer among short trips)"""
import random
import sys

n, A, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 6151 + mode * 29 + n)
a = [random.randint(1, A) for _ in range(n)]
total = n * (n + 1) // 2
k = random.randint(1, total)
if mode == 1:
    k = random.choice([1, total, 2 if total >= 2 else 1, max(1, total - 1)])
elif mode == 2:
    k = max(1, min(total, total // 2 + random.randint(-n, n)))
elif mode == 3:
    v = random.randint(1, A)
    a = [v] * n
elif mode == 4:
    a = [random.randint(1, min(A, 3)) for _ in range(n)]
elif mode == 5:
    a = [random.randint(1, max(1, A // 10 ** 4)) for _ in range(n)]
    a[random.randrange(n)] = A
    k = random.randint(max(1, total - 3 * n), total)
elif mode == 6:
    k = max(1, min(total, n + random.randint(-n // 2, n // 2)))
print(n, k)
print(' '.join(map(str, a)))
