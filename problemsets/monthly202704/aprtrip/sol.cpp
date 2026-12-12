#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int n, k;
vector<ll> a;
ll days(ll D) {  // fewest days if a day is at most D metres
    ll cnt = 1, cur = 0;
    for (ll x : a) {
        if (x > D) return LLONG_MAX;
        if (cur + x > D) { cnt++; cur = 0; }
        cur += x;
    }
    return cnt;
}
int main() {
    if (scanf("%d %d", &n, &k) != 2) return 0;
    a.resize(n);
    ll lo = 0, hi = 0;
    for (auto &x : a) { scanf("%lld", &x); lo = max(lo, x); hi += x; }
    while (lo < hi) {
        ll mid = lo + (hi - lo) / 2;
        if (days(mid) <= k) hi = mid; else lo = mid + 1;
    }
    printf("%lld %lld\n", lo, days(lo));
}
