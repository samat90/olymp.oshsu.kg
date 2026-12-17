import sys
d = sys.stdin.read().split()
n = int(d[0])
lens = list(map(int, d[1:1 + n]))
M = max(lens) + 1
G = [0] * (M + 1)
for k in range(1, M + 1):
    s = set()
    for a in range(k):
        s.add(G[a] ^ G[k - 1 - a])
    for a in range(k - 1):
        s.add(G[a] ^ G[k - 2 - a])
    m = 0
    while m in s:
        m += 1
    G[k] = m
X = 0
for x in lens:
    X ^= G[x]
wins = 0
for i, x in enumerate(lens):
    rest = X ^ G[x]
    for p in range(x):            # knock pin p
        if rest ^ G[p] ^ G[x - 1 - p] == 0:
            wins += 1
    for p in range(x - 1):        # knock pins p, p + 1
        if rest ^ G[p] ^ G[x - 2 - p] == 0:
            wins += 1
print(wins)
