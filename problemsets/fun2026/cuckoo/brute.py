import sys


def main():
    a, d, b = sys.stdin.read().split()
    d = int(d)
    x = int(a[:2]) * 60 + int(a[3:])
    y = d * 1440 + int(b[:2]) * 60 + int(b[3:])
    total = 0
    for t in range(x, y + 1):
        h, m = divmod(t % 1440, 60)
        if m == 0:
            total += (h % 12) or 12
        elif m == 30:
            total += 1
    print(total)


main()
