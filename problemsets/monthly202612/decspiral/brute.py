# Walks the spiral cell by cell (only for small numbers and coordinates).
import sys

d = sys.stdin.read().split()
q = int(d[0])
queries, p, need_v, need_r = [], 1, 1, 0
for _ in range(q):
    if d[p] == '1':
        x, y = int(d[p + 1]), int(d[p + 2])
        queries.append((1, x, y))
        need_r = max(need_r, abs(x), abs(y))
        p += 3
    else:
        v = int(d[p + 1])
        queries.append((2, v))
        need_v = max(need_v, v)
        p += 2
limit = max(need_v, (2 * need_r + 1) ** 2)
pos, num = {}, {}
x = y = 0
v = 1
dirs = [(1, 0), (0, 1), (-1, 0), (0, -1)]
step, di = 1, 0
pos[1], num[(0, 0)] = (0, 0), 1
while v < limit:
    for _ in range(2):
        dx, dy = dirs[di % 4]
        for _ in range(step):
            if v >= limit:
                break
            x, y, v = x + dx, y + dy, v + 1
            pos[v], num[(x, y)] = (x, y), v
        di += 1
    step += 1
out = []
for item in queries:
    out.append(str(num[(item[1], item[2])]) if item[0] == 1 else '%d %d' % pos[item[1]])
print('\n'.join(out))
