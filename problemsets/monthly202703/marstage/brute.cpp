// Full search over all subsets of shows: a subset works if, sorted by start, every next show starts
// at least d after the previous one ends.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    ll d;
    scanf("%d %lld", &n, &d);
    vector<pair<ll, ll>> a(n);  // (start, end)
    for (auto &p : a) scanf("%lld %lld", &p.first, &p.second);
    sort(a.begin(), a.end());
    int best = 0;
    for (int mask = 1; mask < (1 << n); mask++) {
        int c = __builtin_popcount(mask);
        if (c <= best) continue;
        bool ok = true;
        int prev = -1;
        for (int i = 0; i < n && ok; i++) {
            if (!(mask >> i & 1)) continue;
            if (prev >= 0 && a[i].first < a[prev].second + d) ok = false;
            prev = i;
        }
        if (ok) best = c;
    }
    printf("%d\n", best);
}
