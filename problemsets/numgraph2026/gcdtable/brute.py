import sys
from math import gcd
# the whole table cell by cell
n = int(sys.stdin.read())
s = 0
for i in range(1, n + 1):
    for j in range(1, n + 1):
        s += gcd(i, j)
print(s % (10 ** 9 + 7))
