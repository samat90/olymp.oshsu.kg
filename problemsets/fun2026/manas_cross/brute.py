import sys


def main():
    data = sys.stdin.read().split()
    n, L, T = int(data[0]), int(data[1]), int(data[2])
    v = list(map(int, data[3:3 + n]))
    total = 0
    for i in range(n):
        for j in range(n):
            if v[i] > v[j]:
                total += T * (v[i] - v[j]) // L
    print(total)


main()
