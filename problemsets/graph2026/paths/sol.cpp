// Breadth-first search from crossing 1: dist[v] is the length of a shortest route, ways[v] the number of
// shortest routes modulo 1e9+7. A road u-v with dist[v] = dist[u] + 1 continues every shortest route to u.
#include <bits/stdc++.h>
using namespace std;
const long long MOD = 1000000007;

int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<vector<int>> g(n + 1);
    for (int i = 0; i < m; i++) {
        int u, v;
        scanf("%d %d", &u, &v);
        g[u].push_back(v);
        g[v].push_back(u);
    }
    vector<int> dist(n + 1, -1);
    vector<long long> ways(n + 1, 0);
    queue<int> q;
    dist[1] = 0;
    ways[1] = 1;
    q.push(1);
    while (!q.empty()) {
        int u = q.front();
        q.pop();
        for (int v : g[u]) {
            if (dist[v] == -1) {
                dist[v] = dist[u] + 1;
                q.push(v);
            }
            if (dist[v] == dist[u] + 1) ways[v] = (ways[v] + ways[u]) % MOD;
        }
    }
    if (dist[n] == -1) printf("-1\n");
    else printf("%d %lld\n", dist[n], ways[n]);
}
