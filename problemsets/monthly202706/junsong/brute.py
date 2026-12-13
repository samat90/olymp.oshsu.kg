# Plain recursion over the last letters, without remembering results: exponential, only for short strings.
import sys

d = sys.stdin.read().split()
s, t = d[0], d[1]


def edits(i, j):
    if i == 0:
        return j
    if j == 0:
        return i
    best = edits(i - 1, j - 1) + (s[i - 1] != t[j - 1])
    best = min(best, edits(i - 1, j) + 1, edits(i, j - 1) + 1)
    return best


print(edits(len(s), len(t)))
