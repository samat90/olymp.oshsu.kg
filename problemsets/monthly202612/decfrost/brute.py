import sys

d = sys.stdin.read().split()
n = int(d[0])
t = [int(x) for x in d[1:1 + n]]
cold = [x < 0 for x in t]
total = sum(cold)
periods = sum(1 for i in range(n) if cold[i] and (i == 0 or not cold[i - 1]))
best = 0
for i in range(n):
    j = i
    while j < n and cold[j]:
        j += 1
    best = max(best, j - i)
print(total, periods, best)
