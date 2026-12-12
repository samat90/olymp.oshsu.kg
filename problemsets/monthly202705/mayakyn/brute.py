# Try every split of the akyns into two rounds (n is small).
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
pairs = [(int(d[2 + 2 * i]) - 1, int(d[3 + 2 * i]) - 1) for i in range(m)]
best = -1
for mask in range(1 << n):
    if all(((mask >> a) & 1) != ((mask >> b) & 1) for a, b in pairs):
        best = max(best, bin(mask).count('1'))
print(best)
