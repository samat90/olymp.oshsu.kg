"""gen.py n maxT mode seed: mode 0 random with deadlines around the half of the total work, 1 tight: deadlines are
prefix sums of a random order with some noise, 2 an early long job followed by many short ones (take-if-fits fails),
3 short jobs with late deadlines and long jobs with early ones (shortest-first fails), 4 all jobs equal,
5 every job fits (answer n), 6 many jobs with t > d (impossible ones mixed in), 7 equal deadlines,
8 very long jobs with deadlines near 10^9, 9 blocks: long jobs repeatedly push out short ones"""
import random
import sys

n, T, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 4049 + n * 29 + mode)
LIM = 10 ** 9
jobs = []
if mode == 0:
    ts = [random.randint(1, T) for _ in range(n)]
    total = sum(ts)
    jobs = [(t, random.randint(1, min(LIM, max(1, total // 2)))) for t in ts]
elif mode == 1:
    ts = [random.randint(1, T) for _ in range(n)]
    s = 0
    for t in ts:
        s += t
        jobs.append((t, max(1, min(LIM, s + random.randint(-T, T // 2)))))
elif mode == 2:
    unit = max(1, T // max(1, n))
    big = min(LIM, unit * n // 2 + 1)
    jobs.append((big, big))
    s = 0
    for i in range(n - 1):
        t = random.randint(1, unit)
        s += t
        jobs.append((t, min(LIM, big + s - random.randint(0, t))))
elif mode == 3:
    for i in range(n):
        if i % 2:
            t = random.randint(1, max(1, T // 100))
            jobs.append((t, LIM))
        else:
            t = random.randint(T // 2 + 1, T) if T > 1 else 1
            jobs.append((t, random.randint(t, min(LIM, 3 * t))))
elif mode == 4:
    t = random.randint(1, T)
    jobs = [(t, random.randint(t, min(LIM, t * n)))] * n
elif mode == 5:
    ts = [random.randint(1, max(1, min(T, LIM // n))) for _ in range(n)]
    s = 0
    for t in ts:
        s += t
        jobs.append((t, min(LIM, s + random.randint(0, 5))))
elif mode == 6:
    ts = [random.randint(1, T) for _ in range(n)]
    total = sum(ts)
    for t in ts:
        if random.random() < 0.4:
            jobs.append((t, random.randint(1, t)))  # t > d unless equal
        else:
            jobs.append((t, random.randint(1, min(LIM, max(1, total // 3)))))
elif mode == 7:
    D = random.randint(1, LIM)
    jobs = [(random.randint(1, T), D) for _ in range(n)]
elif mode == 8:
    for i in range(n):
        t = random.randint(LIM // 2, LIM) if i % 3 == 0 else random.randint(1, 1000)
        jobs.append((t, random.randint(LIM - 10 ** 6, LIM)))
else:
    blk = max(2, n // 1000)
    s = 0
    while len(jobs) < n:
        for _ in range(blk):
            t = random.randint(1, max(1, T // 1000))
            s += t
            jobs.append((t, min(LIM, s)))
        t = random.randint(max(1, T // 10), max(1, T // 5))
        jobs.append((t, min(LIM, s + t // 2)))
    jobs = jobs[:n]
random.shuffle(jobs)
assert len(jobs) == n and all(1 <= t <= LIM and 1 <= d <= LIM for t, d in jobs)
print(n)
print('\n'.join('%d %d' % j for j in jobs))
