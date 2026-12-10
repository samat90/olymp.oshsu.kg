import sys


def hm(s):
    return int(s[:2]) * 60 + int(s[3:])


def main():
    a, d, b = sys.stdin.read().split()
    d = int(d)
    excl = [0] * 1441  # excl[m] = кукований в минутах 0..m-1 одних суток
    for m in range(1440):
        c = 0
        if m % 60 == 0:
            c = (m // 60) % 12 or 12
        elif m % 60 == 30:
            c = 1
        excl[m + 1] = excl[m] + c
    day = excl[1440]  # 180

    def g(x):  # кукований в минутах [0, x)
        return x // 1440 * day + excl[x % 1440]

    print(g(d * 1440 + hm(b) + 1) - g(hm(a)))


main()
