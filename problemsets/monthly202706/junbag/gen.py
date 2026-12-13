"""gen.py n maxw W mode seed: mode 0 random weights 1..maxw and uses, 1 use close to weight (greedy by use per gram
fails), 2 one light very useful item and heavy ones that fill the bag exactly, 3 equal use per gram with different
weights, 4 all items fit together, 5 many items heavier than the bag, 6 big uses up to 10^9"""
import random
import sys

n, maxw, cap, mode, seed = (int(x) for x in sys.argv[1:6])
rnd = random.Random(seed * 4421 + n * 11 + maxw * 3 + cap + mode)
items = []
for i in range(n):
    w = rnd.randint(1, maxw)
    if mode == 0:
        v = rnd.randint(0, 10 ** 6)
    elif mode == 1:
        v = w * 1000 + rnd.randint(-999, 999)
    elif mode == 2:
        if i == 0:
            w, v = max(1, cap // 10 + 1), 10 ** 6
        else:
            w = rnd.choice([max(1, cap // 2), max(1, cap // 3), max(1, cap // 6)])
            v = w * 20 + rnd.randint(0, 5)
    elif mode == 3:
        v = w * 37
    elif mode == 4:
        w = rnd.randint(1, max(1, cap // n))
        v = rnd.randint(0, 10 ** 9)
    elif mode == 5:
        w = rnd.randint(cap + 1, max(cap + 1, maxw)) if rnd.random() < 0.8 else rnd.randint(1, max(1, cap // 5))
        v = rnd.randint(0, 10 ** 9)
    else:
        v = rnd.randint(10 ** 9 - 1000, 10 ** 9)
    items.append((min(w, 10 ** 5), max(0, v)))
print(n, cap)
print('\n'.join('%d %d' % item for item in items))
