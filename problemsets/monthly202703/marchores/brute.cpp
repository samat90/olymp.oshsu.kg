// Exhaustive search over all orders via subsets: f[mask] = the earliest moment when all jobs of mask can be
// finished on time in some order (the last job of the order is tried in every possible way).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    scanf("%d", &n);
    vector<ll> t(n), d(n);
    for (int i = 0; i < n; i++) scanf("%lld %lld", &t[i], &d[i]);
    const ll INF = LLONG_MAX;
    vector<ll> f(1 << n, INF);
    f[0] = 0;
    int best = 0;
    for (int mask = 1; mask < (1 << n); mask++) {
        for (int j = 0; j < n; j++) {
            if (!(mask >> j & 1)) continue;
            ll prev = f[mask ^ (1 << j)];
            if (prev == INF) continue;
            ll fin = prev + t[j];
            if (fin <= d[j] && fin < f[mask]) f[mask] = fin;
        }
        if (f[mask] != INF) best = max(best, __builtin_popcount(mask));
    }
    printf("%d\n", best);
}
