# Direct loop over the days of every question.
import sys

d = sys.stdin.read().split()
n, q, k = int(d[0]), int(d[1]), int(d[2])
c = [int(x) for x in d[3:3 + n]]
pos = 3 + n
out = []
for _ in range(q):
    l, r = int(d[pos]), int(d[pos + 1])
    pos += 2
    total = 0
    crowded = 0
    for i in range(l - 1, r):
        total += c[i]
        if c[i] >= k:
            crowded += 1
    out.append('%d %d' % (total, crowded))
print('\n'.join(out))
