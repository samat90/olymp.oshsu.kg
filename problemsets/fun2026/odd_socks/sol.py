import sys


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    a = list(map(int, data[1:1 + n]))
    x = 0
    for v in a:
        x ^= v
    low = x & -x
    p = q = 0
    for v in a:
        if v & low:
            p ^= v
        else:
            q ^= v
    print(min(p, q), max(p, q))


main()
