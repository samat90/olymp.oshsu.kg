"""gen.py n maxlen k mode seed: n words of length 1..maxlen over the first k letters.
mode 0 random, 1 every word is a shuffle of one base word (all pairs are anagrams), 2 all words distinct as letter
sets (no pairs), 3 traps for weak keys: equal length and equal sum of letter codes but different letters
(like ad / bc), words like ab / aab, 4 several groups of shuffles of a few base words, 5 identical words,
6 a few very long words and many short ones"""
import random
import sys

n, L, k, mode, seed = (int(x) for x in sys.argv[1:6])
random.seed(seed * 9173 + n * 3 + L * 17 + k * 29 + mode)
alpha = 'abcdefghijklmnopqrstuvwxyz'[:k]


def rnd(length):
    return ''.join(random.choice(alpha) for _ in range(length))


def shuffled(w):
    t = list(w)
    random.shuffle(t)
    return ''.join(t)


words = []
if mode == 0:
    words = [rnd(random.randint(1, L)) for _ in range(n)]
elif mode == 1:
    base = rnd(L)
    words = [shuffled(base) for _ in range(n)]
elif mode == 2:
    seen = set()
    while len(words) < n:
        w = rnd(random.randint(1, L))
        key = ''.join(sorted(w))
        if key not in seen:
            seen.add(key)
            words.append(w)
elif mode == 3:
    for _ in range(n):
        r = random.random()
        length = random.randint(2, L)
        w = list(rnd(length))
        if r < 0.5:
            # move one letter up and another one down: same length, same sum of codes
            i, j = random.sample(range(length), 2)
            if w[i] < alpha[-1] and w[j] > alpha[0]:
                w[i] = chr(ord(w[i]) + 1)
                w[j] = chr(ord(w[j]) - 1)
        elif r < 0.75:
            w = list('a' * random.randint(1, 3) + 'b' * random.randint(1, 3))
        words.append(shuffled(''.join(w)))
    base = rnd(max(2, L // 2))
    words[0] = base
    if n > 1:
        words[1] = shuffled(base)
elif mode == 4:
    bases = [rnd(random.randint(1, L)) for _ in range(random.randint(1, 20))]
    words = [shuffled(random.choice(bases)) for _ in range(n)]
elif mode == 5:
    w = rnd(L)
    words = [w] * n
else:
    long_count = max(1, n // 1000)
    long_len = max(1, L)
    base = rnd(long_len)
    words = [shuffled(base) for _ in range(long_count)] + [rnd(random.randint(1, 3)) for _ in range(n - long_count)]
    random.shuffle(words)
print(n)
print('\n'.join(words))
