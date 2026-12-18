// Add a virtual village 0 joined to every village i by a line of cost c_i (building a station there).
// A valid plan is exactly a spanning tree of villages 0..n, so the answer is the minimum spanning tree (Kruskal).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

vector<int> par;
int find(int x) {
    while (par[x] != x) x = par[x] = par[par[x]];
    return x;
}

int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<array<ll, 3>> e;
    e.reserve(n + m);
    for (int i = 1; i <= n; i++) {
        ll c;
        if (scanf("%lld", &c) != 1) return 0;
        e.push_back({c, 0, i});
    }
    for (int i = 0; i < m; i++) {
        ll a, b, w;
        if (scanf("%lld %lld %lld", &a, &b, &w) != 3) return 0;
        e.push_back({w, a, b});
    }
    sort(e.begin(), e.end());
    par.resize(n + 1);
    iota(par.begin(), par.end(), 0);
    ll total = 0;
    for (auto &x : e) {
        int a = find((int)x[1]), b = find((int)x[2]);
        if (a != b) {
            par[a] = b;
            total += x[0];
        }
    }
    printf("%lld\n", total);
}
