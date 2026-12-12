# Bubble sort itself: swap neighbours while the left one is taller, count the swaps.
import sys

d = sys.stdin.read().split()
n = int(d[0])
a = [int(x) for x in d[1:1 + n]]
swaps = 0
changed = True
while changed:
    changed = False
    for i in range(n - 1):
        if a[i] > a[i + 1]:
            a[i], a[i + 1] = a[i + 1], a[i]
            swaps += 1
            changed = True
print(swaps)
