import sys
n = int(sys.stdin.read().split()[0])
ok = bytearray(n + 1)
x = 0
while x * x <= n:
    y = x
    while x * x + y * y <= n:
        ok[x * x + y * y] = 1
        y += 1
    x += 1
print(sum(ok[1:]))
