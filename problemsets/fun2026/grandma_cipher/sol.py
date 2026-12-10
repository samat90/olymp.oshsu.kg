import sys


def main():
    data = sys.stdin.read().split()
    t = int(data[0])
    r = data[1]
    n = len(r)
    p = list(range(0, n, 2)) + list(range(1, n, 2))  # после замеса r[j] = s[p[j]]
    seen = [False] * n
    pt = [0] * n  # после t замесов r[j] = s[p^t[j]]
    for i in range(n):
        if seen[i]:
            continue
        cyc = []
        x = i
        while not seen[x]:
            seen[x] = True
            cyc.append(x)
            x = p[x]
        L = len(cyc)
        sh = t % L
        for idx, v in enumerate(cyc):
            pt[v] = cyc[(idx + sh) % L]
    s = [''] * n
    for j in range(n):
        s[pt[j]] = r[j]
    print(''.join(s))


main()
