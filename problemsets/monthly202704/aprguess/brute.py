# Small n: builds the whole table of answers for 1..n by recursion over segments.
# Large n: walks down the implicit tree of segments recursively.
import sys

sys.setrecursionlimit(10000)
d = sys.stdin.read().split()
T = int(d[0])


def fill(lo, hi, depth, table):
    if lo > hi:
        return
    m = (lo + hi) // 2
    table[m] = depth
    fill(lo, m - 1, depth + 1, table)
    fill(m + 1, hi, depth + 1, table)


def find(lo, hi, x):
    m = (lo + hi) // 2
    if m == x:
        return 1
    return 1 + (find(lo, m - 1, x) if x < m else find(m + 1, hi, x))


tables = {}
out = []
for t in range(T):
    n, x = int(d[1 + 2 * t]), int(d[2 + 2 * t])
    if n <= 2000:
        if n not in tables:
            tab = {}
            fill(1, n, 1, tab)
            tables[n] = tab
        out.append(tables[n][x])
    else:
        out.append(find(1, n, x))
print('\n'.join(map(str, out)))
