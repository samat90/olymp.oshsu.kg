import sys


def main():
    data = sys.stdin.read().split()
    n, T = int(data[0]), int(data[1])
    best = None
    for i in range(n):
        s, d, e = int(data[2 + 3 * i]), int(data[3 + 3 * i]), int(data[4 + 3 * i])
        if e < T:
            continue
        if s >= T:
            t = s
        else:
            t = s + (T - s + d - 1) // d * d
            if t > e:
                continue
        if best is None or t < best[0]:
            best = (t, i + 1)
    print('%d %d' % best if best else 'Пешком')


main()
