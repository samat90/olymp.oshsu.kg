# Dynamic programming over all sums 0..n with the coins k^i <= n (only for small n).
import sys

d = sys.stdin.read().split()
T = int(d[0])
out = []
for t in range(T):
    n, k = int(d[1 + 2 * t]), int(d[2 + 2 * t])
    coins = [1]
    while coins[-1] * k <= n:
        coins.append(coins[-1] * k)
    best = [0] + [n + 1] * n
    for s in range(1, n + 1):
        b = n + 1
        for c in coins:
            if c > s:
                break
            if best[s - c] + 1 < b:
                b = best[s - c] + 1
        best[s] = b
    out.append(str(best[n]))
print('\n'.join(out))
