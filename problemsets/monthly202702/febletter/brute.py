import sys

s = sys.stdin.read().split()[0]
present = sorted(set(s))
best = None
for c in present:
    if best is None or s.count(c) > s.count(best):
        best = c
print(len(present), best, s.count(best))
