# Drinks the bottles one by one (only for small n).
import sys

n, k = (int(x) for x in sys.stdin.read().split()[:2])
full, empty, total = n, 0, 0
while full > 0:
    full -= 1
    total += 1
    empty += 1
    if empty == k:
        empty = 0
        full += 1
print(total, empty)
