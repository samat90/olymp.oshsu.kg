"""gen.py n k mode seed: strings of length n.
mode 0 random over the first k letters, 1 Thue-Morse word over a, b (breaks hashing modulo 2^64),
2 one letter only, 3 Fibonacci word, 4 a random block of length k repeated with a few changed letters,
5 a random word written twice with one letter between, 6 different letters only (n <= 26),
7 random over 26 letters with a long piece planted twice, 8 several words of the same length, each written twice"""
import random
import sys

n, k, mode, seed = (int(x) for x in sys.argv[1:5])
random.seed(seed * 9967 + n * 7 + k * 13 + mode)
alpha = 'abcdefghijklmnopqrstuvwxyz'


def rnd(m, letters=alpha[:k]):
    return [random.choice(letters) for _ in range(m)]


if mode == 0:
    s = rnd(n)
elif mode == 1:
    shift = random.randint(0, 1000)
    s = ['ab'[bin(i + shift).count('1') % 2] for i in range(n)]
elif mode == 2:
    s = [random.choice(alpha)] * n
elif mode == 3:
    a, b = 'a', 'ab'
    while len(b) < n:
        a, b = b, b + a
    s = list(b[:n])
elif mode == 4:
    block = rnd(k, alpha)
    s = [block[i % k] for i in range(n)]
    for _ in range(random.randint(1, 5)):
        s[random.randrange(n)] = random.choice(alpha)
elif mode == 5:
    h = (n - 1) // 2
    w = rnd(h, alpha)
    s = w + [random.choice(alpha)] + w
    s = s[:n]
    while len(s) < n:
        s.append(random.choice(alpha))
elif mode == 6:
    s = random.sample(alpha, n)
elif mode == 7:
    s = rnd(n, alpha)
    length = random.randint(n // 4, n // 2)
    piece = rnd(length, alpha)
    for _ in range(2):
        p = random.randint(0, n - length)
        s[p:p + length] = piece
else:
    words = max(1, k)
    length = max(1, n // (2 * words) - 3)
    ws = [rnd(length, alpha) for _ in range(words)]
    order = list(range(words)) * 2
    random.shuffle(order)
    s = []
    for i in order:
        s += ws[i] + rnd(random.randint(1, 3), alpha)
    s = s[:n]
    while len(s) < n:
        s.append(random.choice(alpha))
print(''.join(s))
