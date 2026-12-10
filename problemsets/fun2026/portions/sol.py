import sys


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    a = sorted(map(int, data[2:2 + n]))
    b = sorted(map(int, data[2 + n:2 + n + m]))
    j = 0
    res = 0
    for x in a:
        while j < m and b[j] < x:
            j += 1
        if j < m and b[j] <= 2 * x:
            res += 1
            j += 1
    print(res)


main()
