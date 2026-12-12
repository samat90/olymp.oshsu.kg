import sys

d = sys.stdin.read().split()
q = int(d[0])
out = []
for i in range(q):
    l, r = int(d[1 + 2 * i]), int(d[2 + 2 * i])
    pal = [x for x in range(l, r + 1) if str(x) == str(x)[::-1]]
    out.append('%d %d' % (len(pal), pal[-1]) if pal else '0 -1')
print('\n'.join(out))
