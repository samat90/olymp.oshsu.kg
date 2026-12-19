import sys
from math import gcd
# all pairs directly
d = sys.stdin.read().split()
n = int(d[0])
a = [int(x) for x in d[1:1 + n]]
s = 0
for i in range(n):
    for j in range(i + 1, n):
        s += a[i] * a[j] // gcd(a[i], a[j])
print(s % (10 ** 9 + 7))
