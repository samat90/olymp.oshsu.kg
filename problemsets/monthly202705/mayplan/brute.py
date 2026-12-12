# Simulate the semesters one by one: take every subject whose required subjects were all passed earlier.
import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
need = [set() for _ in range(n + 1)]
for i in range(m):
    need[int(d[3 + 2 * i])].add(int(d[2 + 2 * i]))
passed = set()
left = set(range(1, n + 1))
sizes = []
while left:
    now = [v for v in left if need[v] <= passed]
    if not now:
        break
    sizes.append(len(now))
    passed.update(now)
    left.difference_update(now)
print(-1 if left else '%d %d' % (len(sizes), max(sizes)))
