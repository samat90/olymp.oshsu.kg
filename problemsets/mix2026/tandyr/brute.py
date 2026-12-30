import heapq
import sys
# minute-free simulation: take the samsas in the order they are ready
d = sys.stdin.read().split()
n, m = int(d[0]), int(d[1])
heap = []
for i in range(n):
    t, k, c = int(d[2 + 3 * i]), int(d[3 + 3 * i]), int(d[4 + 3 * i])
    heapq.heappush(heap, (t, 1, t, k, c))  # ready time, samsas in the current batch
for _ in range(m):
    time, done, t, k, c = heapq.heappop(heap)
    if done == k:
        heapq.heappush(heap, (time + c + t, 1, t, k, c))
    else:
        heapq.heappush(heap, (time + t, done + 1, t, k, c))
print(time)
