#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int n, m;
vector<ll> p, s;
// Can the shepherds visit every sheep point within T seconds?
bool can(ll T) {
    int j = 0;  // first sheep not visited yet
    for (int i = 0; i < n && j < m; i++) {
        ll reach;
        if (s[j] < p[i]) {
            ll d = p[i] - s[j];
            if (d > T) return false;
            reach = p[i] + max((T - d) / 2, T - 2 * d);  // left first, or right first and back
        } else {
            reach = p[i] + T;
        }
        while (j < m && s[j] <= reach) j++;
    }
    return j == m;
}
int main() {
    if (scanf("%d %d", &n, &m) != 2) return 0;
    p.resize(n); s.resize(m);
    for (auto &x : p) scanf("%lld", &x);
    for (auto &x : s) scanf("%lld", &x);
    sort(p.begin(), p.end());
    sort(s.begin(), s.end());
    ll lo = 0, hi = 5000000000LL;
    while (lo < hi) {
        ll mid = (lo + hi) / 2;
        if (can(mid)) hi = mid; else lo = mid + 1;
    }
    printf("%lld\n", lo);
}
