import sys


def main():
    data = sys.stdin.read().split()
    n, L, T = int(data[0]), int(data[1]), int(data[2])
    v = sorted(map(int, data[3:3 + n]))
    qs = []
    rs = []
    for x in v:
        q, r = divmod(T * x, L)
        qs.append(q)
        rs.append(r)
    # пара (j < i в порядке скоростей) даёт q_i - q_j - [r_i < r_j]
    total = sum(qs[i] * (2 * i - n + 1) for i in range(n))
    # число пар j < i с r_j > r_i (строго): инверсии через дерево Фенвика
    vals = sorted(set(rs))
    idx = {x: i + 1 for i, x in enumerate(vals)}
    m = len(vals)
    tree = [0] * (m + 2)
    inv = 0
    for i in range(n):
        p = idx[rs[i]]
        # сколько уже добавленных с рангом больше p
        s = 0
        x = p
        while x > 0:
            s += tree[x]
            x -= x & -x
        inv += i - s
        x = p
        while x <= m:
            tree[x] += 1
            x += x & -x
    print(total - inv)


main()
