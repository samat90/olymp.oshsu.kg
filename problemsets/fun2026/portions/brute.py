import sys


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    a = list(map(int, data[2:2 + n]))
    b = list(map(int, data[2 + n:2 + n + m]))
    best = 0

    def go(i, used, cnt):
        nonlocal best
        best = max(best, cnt)
        if i == n:
            return
        go(i + 1, used, cnt)
        for j in range(m):
            if not used >> j & 1 and a[i] <= b[j] <= 2 * a[i]:
                go(i + 1, used | 1 << j, cnt + 1)

    go(0, 0, 0)
    print(best)


main()
