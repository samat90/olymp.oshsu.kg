# Writes every number of the segment in base b and adds up its digits (only for short segments).
import sys

d = sys.stdin.read().split()
T = int(d[0])
out = []
for t in range(T):
    l, r, b = (int(x) for x in d[1 + 3 * t:4 + 3 * t])
    total = 0
    for x in range(l, r + 1):
        while x:
            total += x % b
            x //= b
    out.append(str(total))
print('\n'.join(out))
