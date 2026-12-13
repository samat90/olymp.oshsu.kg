import sys
from functools import lru_cache

sys.setrecursionlimit(10000)

d = sys.stdin.read().split()
n, k = int(d[0]), int(d[1])
bad = set(int(x) for x in d[2:2 + k])


@lru_cache(maxsize=None)
def count(i):
    if i == n:
        return 1
    if i > n or i in bad:
        return 0
    return count(i + 1) + count(i + 2)


print(count(0) % (10 ** 9 + 7))
