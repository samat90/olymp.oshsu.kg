// Prefix sums: a period (l, r] has sum K iff P[l] = P[r] - K. Prefix values are compressed by sorting,
// then for each value we keep how many times it has appeared and its first index.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    ll K;
    if (scanf("%d %lld", &n, &K) != 2) return 0;
    vector<ll> P(n + 1, 0);
    for (int i = 1; i <= n; i++) {
        ll a;
        scanf("%lld", &a);
        P[i] = P[i - 1] + a;
    }
    vector<ll> vals(P);
    sort(vals.begin(), vals.end());
    vals.erase(unique(vals.begin(), vals.end()), vals.end());
    auto id = [&](ll v) {
        auto it = lower_bound(vals.begin(), vals.end(), v);
        return (it != vals.end() && *it == v) ? int(it - vals.begin()) : -1;
    };
    vector<ll> cnt(vals.size(), 0);
    vector<int> first(vals.size(), -1);
    ll total = 0;
    int best = 0;
    for (int r = 0; r <= n; r++) {
        if (r > 0) {
            int j = id(P[r] - K);
            if (j >= 0 && cnt[j] > 0) {
                total += cnt[j];
                best = max(best, r - first[j]);
            }
        }
        int me = id(P[r]);
        if (first[me] < 0) first[me] = r;
        cnt[me]++;
    }
    printf("%lld %d\n", total, best);
}
