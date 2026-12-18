// Dijkstra on states (town, vouchers used): from (u, j) a road of cost w leads to (v, j) for w,
// or to (v, j + 1) for free if a voucher is left. The answer is the least dist over (n, j), j = 0..k.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

int main() {
    int n, m, k;
    if (scanf("%d %d %d", &n, &m, &k) != 3) return 0;
    vector<vector<pair<int, int>>> g(n + 1);
    for (int i = 0; i < m; i++) {
        int u, v, w;
        scanf("%d %d %d", &u, &v, &w);
        g[u].push_back({v, w});
        g[v].push_back({u, w});
    }
    const ll INF = LLONG_MAX / 4;
    int K = k + 1;
    vector<ll> dist((size_t)(n + 1) * K, INF);
    priority_queue<pair<ll, int>, vector<pair<ll, int>>, greater<pair<ll, int>>> pq;
    dist[1 * K + 0] = 0;
    pq.push({0, 1 * K + 0});
    while (!pq.empty()) {
        auto [d, s] = pq.top();
        pq.pop();
        if (d != dist[s]) continue;
        int u = s / K, j = s % K;
        for (auto [v, w] : g[u]) {
            int t = v * K + j;
            if (d + w < dist[t]) { dist[t] = d + w; pq.push({dist[t], t}); }
            if (j < k) {
                t = v * K + j + 1;
                if (d < dist[t]) { dist[t] = d; pq.push({d, t}); }
            }
        }
    }
    ll best = INF;
    for (int j = 0; j <= k; j++) best = min(best, dist[n * K + j]);
    printf("%lld\n", best == INF ? -1LL : best);
}
