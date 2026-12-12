// 0-1 BFS: a step down or along costs 0 and goes to the front of the deque, a climb costs 1 and goes to the back.
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<string> g(n);
    vector<char> buf(m + 2);
    for (int i = 0; i < n; i++) { scanf("%s", buf.data()); g[i] = buf.data(); }
    const int INF = INT_MAX;
    vector<int> dist(n * m, INF);
    deque<int> dq;
    dist[0] = 0;
    dq.push_back(0);
    const int dx[4] = {1, -1, 0, 0}, dy[4] = {0, 0, 1, -1};
    while (!dq.empty()) {
        int c = dq.front();
        dq.pop_front();
        int x = c / m, y = c % m;
        for (int d = 0; d < 4; d++) {
            int a = x + dx[d], b = y + dy[d];
            if (a < 0 || a >= n || b < 0 || b >= m) continue;
            int diff = g[a][b] - g[x][y];
            if (diff > 1 || diff < -1) continue;
            int cost = diff == 1 ? 1 : 0, nc = a * m + b;
            if (dist[c] + cost < dist[nc]) {
                dist[nc] = dist[c] + cost;
                if (cost) dq.push_back(nc);
                else dq.push_front(nc);
            }
        }
    }
    printf("%d\n", dist[n * m - 1] == INF ? -1 : dist[n * m - 1]);
}
