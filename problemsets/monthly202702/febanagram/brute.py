# Compare every pair of words by their letter counts.
import sys
from collections import Counter

d = sys.stdin.read().split()
n = int(d[0])
cnt = [Counter(w) for w in d[1:1 + n]]
pairs = 0
groups = 0
for i in range(n):
    first = True
    for j in range(n):
        if j != i and cnt[i] == cnt[j]:
            if j > i:
                pairs += 1
            else:
                first = False
    if first:
        groups += 1
print(groups, pairs)
