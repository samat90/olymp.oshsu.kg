import sys


def main():
    data = sys.stdin.read().split()
    q = int(data[0])
    for i in range(q):
        a, b = data[1 + 2 * i], data[2 + 2 * i]
        cur = int(a[:2]) * 60 + int(a[3:])
        end = int(b[:2]) * 60 + int(b[3:])
        cnt = 0
        while True:
            s = '%02d%02d' % divmod(cur, 60)
            if s == s[::-1]:
                cnt += 1
            if cur == end:
                break
            cur = (cur + 1) % 1440
        print(cnt)


main()
