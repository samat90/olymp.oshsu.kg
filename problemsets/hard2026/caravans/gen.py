import random
import sys
# gen.py k H maxx m mode seed
#   rand    random starts, gates and closed points
#   wide    gates spread to the right of the starts (no zero rows of the matrix)
#   wall    closed points form horizontal walls with a few gaps
#   corner  closed points crowd right above the starts and below the gates
#   tight   each gate a little to the right of its start
#   bad     some gate lies left of every start that could reach it (answer often 0)
k, H, maxx, m, mode, seed = map(lambda s: s, sys.argv[1:7])
k, H, maxx, m, seed = int(k), int(H), int(maxx), int(m), int(seed)
r = random.Random(seed)


def distinct(cnt, lo, hi):
    return sorted(r.sample(range(lo, hi + 1), cnt))


def wide():
    a = distinct(k, 0, max(k - 1, maxx // 2))
    b = sorted(set(min(maxx, x + r.randint(0, maxx // 2)) for x in a))
    while len(b) < k:
        x = r.randint(0, maxx)
        if x not in b:
            b.append(x)
            b.sort()
    return a, b


def tight():  # each gate a little to the right of its start: the paths have to squeeze past each other
    a = distinct(k, 0, max(k - 1, maxx - max(3, maxx // (2 * k))))
    b = []
    for i, x in enumerate(a):
        nxt = a[i + 1] if i + 1 < k else maxx + 1
        lo = max(x, b[-1] + 1 if b else 0)
        hi = max(lo, min(maxx, nxt + (nxt - x) // 2))
        b.append(r.randint(lo, hi))
    return a, b


if mode == 'wide':
    a, b = wide()
elif mode == 'tight':
    a, b = tight()
elif mode in ('wall', 'corner'):
    a, b = wide() if r.random() < 0.5 else tight()
elif mode == 'bad':
    a = distinct(k, min(maxx // 3, maxx - k + 1), maxx)
    b = distinct(k, 0, maxx)
else:
    a = distinct(k, 0, maxx)
    b = distinct(k, 0, maxx)
assert len(a) == k and len(b) == k and all(b[i] < b[i + 1] for i in range(k - 1)) and max(b) <= maxx
ends = {(x, 0) for x in a} | {(x, H) for x in b}
pts = set()
tries = 0
while len(pts) < m and tries < 50 * m + 100:
    tries += 1
    if mode == 'wall':
        y = r.choice([max(1, H // 3), max(1, 2 * H // 3), r.randint(0, H)])
        x = r.randint(0, maxx)
    elif mode == 'corner':
        if r.random() < 0.5:
            x = r.choice(a) + r.randint(-2, 3)
            y = r.randint(0, min(H, 4))
        else:
            x = r.choice(b) + r.randint(-3, 2)
            y = H - r.randint(0, min(H, 4))
    else:
        x = r.randint(0, maxx)
        y = r.randint(0, H)
    if 0 <= x <= maxx and (x, y) not in ends:
        pts.add((x, y))
pts = list(pts)
r.shuffle(pts)
print(k, H, len(pts))
print(*a)
print(*b)
for x, y in pts:
    print(x, y)
