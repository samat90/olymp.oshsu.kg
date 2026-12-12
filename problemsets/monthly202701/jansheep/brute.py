# Closed formula with big integers: (a^n - 1) / (a - 1) computed modulo m * (a - 1); for small n also a plain loop.
import sys

d = sys.stdin.read().split()
T = int(d[0])
out = []
for t in range(T):
    a, n, m = (int(x) for x in d[1 + 3 * t:4 + 3 * t])
    if n <= 2000:
        s, p = 0, 1
        for _ in range(n):
            s += p
            p *= a
        out.append(str(s % m))
    elif a == 1:
        out.append(str(n % m))
    else:
        mod = m * (a - 1)
        out.append(str((pow(a, n, mod) - 1) % mod // (a - 1)))
print('\n'.join(out))
