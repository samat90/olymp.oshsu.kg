import sys
from collections import Counter


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    c = Counter(data[1:1 + n])
    odd = sorted(int(k) for k, v in c.items() if v % 2)
    print(odd[0], odd[1])


main()
