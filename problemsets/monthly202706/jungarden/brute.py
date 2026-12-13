import sys

d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
a = [[int(d[2 + i * m + j]) for j in range(m)] for i in range(n)]
best = -1


def walk(i, j, total):
    global best
    if i >= n or j >= m or a[i][j] < 0:
        return
    total += a[i][j]
    if i == n - 1 and j == m - 1:
        best = max(best, total)
        return
    walk(i + 1, j, total)
    walk(i, j + 1, total)


walk(0, 0, 0)
print(best)
