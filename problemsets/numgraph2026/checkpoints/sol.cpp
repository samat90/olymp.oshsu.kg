// Dijkstra from town 1 and from town n. A town v is on some fastest route if d1[v] + dn[v] = D, a road (u, w)
// if d1[u] + c + dn[w] = D. Times are positive, so along a fastest route d1 grows strictly. Such a route avoids v
// exactly when it passes another town with the same d1, or uses a road (u, w) with d1[u] < d1[v] < d1[w].
// So v is a checkpoint iff it is the only route town with its d1 and no route road jumps over d1[v].
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
const ll INF = LLONG_MAX / 4;

int n, m;
vector<vector<pair<int, int>>> g;

vector<ll> dijkstra(int s) {
    vector<ll> d(n + 1, INF);
    priority_queue<pair<ll, int>, vector<pair<ll, int>>, greater<pair<ll, int>>> pq;
    d[s] = 0;
    pq.push({0, s});
    while (!pq.empty()) {
        auto [du, u] = pq.top();
        pq.pop();
        if (du != d[u]) continue;
        for (auto [v, c] : g[u])
            if (du + c < d[v]) { d[v] = du + c; pq.push({d[v], v}); }
    }
    return d;
}

int main() {
    if (scanf("%d %d", &n, &m) != 2) return 0;
    g.assign(n + 1, {});
    vector<array<int, 3>> e(m);
    for (auto &x : e) {
        if (scanf("%d %d %d", &x[0], &x[1], &x[2]) != 3) return 0;
        g[x[0]].push_back({x[1], x[2]});
        g[x[1]].push_back({x[0], x[2]});
    }
    vector<ll> d1 = dijkstra(1), dn = dijkstra(n);
    ll D = d1[n];
    vector<ll> keys;
    for (int v = 1; v <= n; v++) if (d1[v] < INF && dn[v] < INF && d1[v] + dn[v] == D) keys.push_back(d1[v]);
    sort(keys.begin(), keys.end());
    vector<ll> uniq = keys;
    uniq.erase(unique(uniq.begin(), uniq.end()), uniq.end());
    int k = uniq.size();
    vector<int> same(k, 0), cover(k + 1, 0);
    auto pos = [&](ll x) { return int(lower_bound(uniq.begin(), uniq.end(), x) - uniq.begin()); };
    for (ll x : keys) same[pos(x)]++;
    for (auto &x : e) {
        for (int t = 0; t < 2; t++) {
            int u = x[t], w = x[1 - t];
            if (d1[u] < INF && dn[w] < INF && d1[u] + x[2] + dn[w] == D) {
                int a = pos(d1[u]), b = pos(d1[w]);
                if (b - a > 1) { cover[a + 1]++; cover[b]--; }
            }
        }
    }
    vector<char> free_(k, 0);
    for (int i = 0, run = 0; i < k; i++) { run += cover[i]; free_[i] = run == 0 && same[i] == 1; }
    vector<int> ans;
    for (int v = 1; v <= n; v++)
        if (d1[v] < INF && dn[v] < INF && d1[v] + dn[v] == D && free_[pos(d1[v])]) ans.push_back(v);
    printf("%d\n", (int)ans.size());
    for (size_t i = 0; i < ans.size(); i++) printf("%d%c", ans[i], i + 1 == ans.size() ? '\n' : ' ');
}
