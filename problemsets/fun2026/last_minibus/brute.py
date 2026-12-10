import sys


def main():
    data = sys.stdin.read().split()
    n, T = int(data[0]), int(data[1])
    best = None
    for i in range(n):
        s, d, e = int(data[2 + 3 * i]), int(data[3 + 3 * i]), int(data[4 + 3 * i])
        t = s
        while t <= e:
            if t >= T and (best is None or (t, i + 1) < best):
                best = (t, i + 1)
            t += d
    print('%d %d' % best if best else 'Пешком')


main()
