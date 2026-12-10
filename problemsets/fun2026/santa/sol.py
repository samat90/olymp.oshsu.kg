import sys


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    a = [int(x) - 1 for x in data[1:1 + n]]
    seen = [False] * n
    c = 0
    for i in range(n):
        if not seen[i]:
            c += 1
            while not seen[i]:
                seen[i] = True
                i = a[i]
    print(c if c > 1 else 0)


main()
