import sys


def main():
    data = sys.stdin.read().split()
    t = int(data[0])
    cur = data[1]
    n = len(cur)
    p = list(range(0, n, 2)) + list(range(1, n, 2))
    for _ in range(t):  # откатываем замесы по одному
        prev = [''] * n
        for j in range(n):
            prev[p[j]] = cur[j]
        cur = ''.join(prev)
    print(cur)


main()
