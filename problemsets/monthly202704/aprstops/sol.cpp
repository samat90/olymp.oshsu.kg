#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int n;
vector<ll> a;
ll cnt(ll X) {  // number of segments with sum <= X
    ll res = 0, sum = 0;
    for (int l = 0, r = 0; r < n; r++) {
        sum += a[r];
        while (sum > X) sum -= a[l++];
        res += r - l + 1;
    }
    return res;
}
int main() {
    ll k;
    if (scanf("%d %lld", &n, &k) != 2) return 0;
    a.resize(n);
    ll hi = 0;
    for (auto &x : a) { scanf("%lld", &x); hi += x; }
    ll lo = 1;
    while (lo < hi) {
        ll mid = lo + (hi - lo) / 2;
        if (cnt(mid) >= k) hi = mid; else lo = mid + 1;
    }
    printf("%lld\n", lo);
}
