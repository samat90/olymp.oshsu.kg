import sys
# keep every assignment of stages that meets the requests read so far; stop when none is left
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
alive = list(range(1 << n))   # bit i set: band i + 1 plays on stage 2
answer = m
for i in range(m):
    a, x, b, y = (int(t) for t in d[2 + 4 * i:6 + 4 * i])
    a -= 1
    b -= 1
    alive = [s for s in alive if (s >> a & 1) == x - 1 or (s >> b & 1) == y - 1]
    if not alive:
        answer = i
        break
print(answer)
