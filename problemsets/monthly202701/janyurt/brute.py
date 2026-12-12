# Counts the rectangles a x b (2 <= a <= b) of every number by trying all a up to sqrt(x) (small numbers only).
import sys

d = sys.stdin.read().split()
q = int(d[0])
qs = [(int(d[1 + 2 * i]), int(d[2 + 2 * i])) for i in range(q)]
N = max(r for _, r in qs)
pre = [0] * (N + 1)
for x in range(1, N + 1):
    ways, a = 0, 2
    while a * a <= x:
        if x % a == 0:
            ways += 1
        a += 1
    pre[x] = pre[x - 1] + (ways == 1)
print('\n'.join(str(pre[r] - pre[l - 1]) for l, r in qs))
