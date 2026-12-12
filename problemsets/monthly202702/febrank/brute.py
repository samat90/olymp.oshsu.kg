# Selection: n times take the best remaining participant, comparing rows field by field.
import sys

d = sys.stdin.read().split()
n = int(d[0])
rows = [(d[1 + 3 * i], int(d[2 + 3 * i]), int(d[3 + 3 * i])) for i in range(n)]


def better(x, y):
    if x[1] != y[1]:
        return x[1] > y[1]
    if x[2] != y[2]:
        return x[2] < y[2]
    a, b = x[0], y[0]
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return a[i] < b[i]
    return len(a) < len(b)


left = rows[:]
out = []
while left:
    best = 0
    for i in range(1, len(left)):
        if better(left[i], left[best]):
            best = i
    out.append(left.pop(best)[0])
print('\n'.join(out))
