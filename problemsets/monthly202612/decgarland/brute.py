import sys
from math import gcd

d = sys.stdin.read().split()
T = int(d[0])
out = []
for t in range(T):
    n, a, b = (int(x) for x in d[1 + 3 * t:4 + 3 * t])
    if n <= 10 ** 6:
        c = [0, 0, 0, 0]
        for i in range(1, n + 1):
            r, s = i % a == 0, i % b == 0
            c[2 if r and s else 0 if r else 1 if s else 3] += 1
    else:  # big n: Python integers, no overflow
        both = n // (a * b // gcd(a, b))
        c = [n // a - both, n // b - both, both, 0]
        c[3] = n - c[0] - c[1] - c[2]
    out.append(' '.join(map(str, c)))
print('\n'.join(out))
