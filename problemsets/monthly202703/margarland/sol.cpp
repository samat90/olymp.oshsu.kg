// Sweep over the sorted points where the brightness changes (l and r + 1), counting whole stretches at once.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int m;
    ll L, k;
    if (scanf("%d %lld %lld", &m, &L, &k) != 3) return 0;
    vector<pair<ll, ll>> ev;
    ev.reserve(2 * m + 2);
    for (int i = 0; i < m; i++) {
        ll l, r, w;
        scanf("%lld %lld %lld", &l, &r, &w);
        ev.push_back({l, w});
        ev.push_back({r + 1, -w});
    }
    ev.push_back({1, 0});
    ev.push_back({L + 1, 0});
    sort(ev.begin(), ev.end());
    ll cur = 0, best = 0, cnt = 0;
    size_t i = 0;
    while (i < ev.size()) {
        ll p = ev[i].first;
        while (i < ev.size() && ev[i].first == p) cur += ev[i].second, i++;
        if (p > L) break;
        ll next = ev[i].first;  // exists: the event at L + 1 is the last one
        best = max(best, cur);
        if (cur >= k) cnt += next - p;
    }
    printf("%lld %lld\n", best, cnt);
}
