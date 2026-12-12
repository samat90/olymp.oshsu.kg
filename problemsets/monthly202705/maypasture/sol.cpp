// Breadth-first search from every unvisited grass cell; the queue is an array, so there is no recursion.
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<string> g(n);
    static char buf[1024];
    for (int i = 0; i < n; i++) { scanf("%s", buf); g[i] = buf; }
    vector<char> seen(n * m, 0);
    vector<int> q(n * m);
    int count = 0, best = 0;
    const int dx[4] = {1, -1, 0, 0}, dy[4] = {0, 0, 1, -1};
    for (int i = 0; i < n; i++)
        for (int j = 0; j < m; j++) {
            if (g[i][j] != '#' || seen[i * m + j]) continue;
            count++;
            int head = 0, tail = 0;
            q[tail++] = i * m + j;
            seen[i * m + j] = 1;
            while (head < tail) {
                int c = q[head++], x = c / m, y = c % m;
                for (int d = 0; d < 4; d++) {
                    int a = x + dx[d], b = y + dy[d];
                    if (a < 0 || a >= n || b < 0 || b >= m || g[a][b] != '#' || seen[a * m + b]) continue;
                    seen[a * m + b] = 1;
                    q[tail++] = a * m + b;
                }
            }
            best = max(best, tail);
        }
    printf("%d %d\n", count, best);
}
