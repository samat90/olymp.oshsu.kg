import sys


def main():
    data = sys.stdin.read().split()
    n, k = int(data[0]), int(data[1])
    free = [0] * k
    wait = 0
    last = 0
    for i in range(n):
        t, d = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        j = free.index(min(free))
        start = max(free[j], t)
        wait += start - t
        free[j] = start + d
        last = max(last, free[j])
    print(wait, last)


main()
