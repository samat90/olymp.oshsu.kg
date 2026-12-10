import sys
from itertools import permutations


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    a = [int(x) - 1 for x in data[1:1 + n]]
    best = n
    for q in permutations(range(n)):
        x, steps = 0, 0
        while True:
            x = q[x]
            steps += 1
            if x == 0:
                break
        if steps == n:
            best = min(best, sum(1 for i in range(n) if q[i] != a[i]))
    print(best)


main()
