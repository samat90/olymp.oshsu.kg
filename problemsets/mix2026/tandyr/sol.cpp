// Binary search on the time T. Tandyr i repeats a cycle of L = k*t + c minutes that gives k samsas,
// so by time T it has baked (T / L) * k + min(k, (T % L) / t) samsas.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

int n;
ll m;
vector<ll> t, k, c;

bool enough(ll T) {
    ll total = 0;
    for (int i = 0; i < n; i++) {
        ll L = k[i] * t[i] + c[i];
        ll got = (T / L) * k[i] + min(k[i], (T % L) / t[i]);  // got <= T / t[i] <= 2.1e18
        total += got;
        if (total >= m) return true;
    }
    return false;
}

int main() {
    if (scanf("%d %lld", &n, &m) != 2) return 0;
    t.resize(n); k.resize(n); c.resize(n);
    ll hi = LLONG_MAX;
    for (int i = 0; i < n; i++) {
        scanf("%lld %lld %lld", &t[i], &k[i], &c[i]);
        ll alone = (m - 1) / k[i] * (k[i] * t[i] + c[i]) + ((m - 1) % k[i] + 1) * t[i];
        hi = min(hi, alone);  // this tandyr alone is done by then
    }
    ll lo = 0;  // enough(lo) is false, enough(hi) is true
    while (hi - lo > 1) {
        ll mid = lo + (hi - lo) / 2;
        if (enough(mid)) hi = mid; else lo = mid;
    }
    printf("%lld\n", hi);
}
