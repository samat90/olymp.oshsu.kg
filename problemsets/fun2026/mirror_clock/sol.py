import sys


def main():
    data = sys.stdin.read().split()
    q = int(data[0])
    mirror = [0] * 1440
    for h in range(24):
        for m in range(60):
            s = '%02d%02d' % (h, m)
            if s == s[::-1]:
                mirror[h * 60 + m] = 1
    pre = [0] * 1441  # pre[i] = зеркальных в минутах 0..i-1
    for i in range(1440):
        pre[i + 1] = pre[i] + mirror[i]
    out = []
    for i in range(q):
        a, b = data[1 + 2 * i], data[2 + 2 * i]
        x = int(a[:2]) * 60 + int(a[3:])
        y = int(b[:2]) * 60 + int(b[3:])
        if x <= y:
            out.append(pre[y + 1] - pre[x])
        else:
            out.append(pre[1440] - pre[x] + pre[y + 1])
    print('\n'.join(map(str, out)))


main()
