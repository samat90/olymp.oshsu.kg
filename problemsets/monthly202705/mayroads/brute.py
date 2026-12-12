import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
roads = [(int(d[2 + 2 * i]), int(d[3 + 2 * i])) for i in range(m)]
best_v, best_c, alone = 0, -1, 0
for v in range(1, n + 1):
    c = sum(1 for a, b in roads if a == v or b == v)
    if c > best_c:
        best_v, best_c = v, c
    if c == 0:
        alone += 1
print(best_v, best_c, alone)
