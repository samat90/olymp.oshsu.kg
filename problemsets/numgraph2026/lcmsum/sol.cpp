// 1/gcd(x, y) = sum of h(d) over d | gcd(x, y), where h = mu * (1/id) (Dirichlet convolution).
// Then the sum of x*y/gcd(x, y) over all ordered pairs is sum over d of h(d) * S(d)^2, where S(d) is the sum of
// the intervals divisible by d. Pairs (i, i) give a_i each; the rest is counted twice.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
const ll MOD = 1000000007;

int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    const int M = 1000000;
    vector<int> cnt(M + 1, 0);
    ll self = 0;
    for (int i = 0; i < n; i++) {
        int x;
        if (scanf("%d", &x) != 1) return 0;
        cnt[x]++;
        self = (self + x) % MOD;
    }
    int top = 1;
    for (int x = M; x >= 1; x--) if (cnt[x]) { top = x; break; }
    vector<ll> inv(top + 1, 1);
    for (int i = 2; i <= top; i++) inv[i] = (MOD - (MOD / i) * inv[MOD % i] % MOD) % MOD;
    vector<int> mu(top + 1, 0), primes;
    vector<char> comp(top + 1, 0);
    mu[1] = 1;
    for (int i = 2; i <= top; i++) {
        if (!comp[i]) { primes.push_back(i); mu[i] = -1; }
        for (int p : primes) {
            if ((ll)p * i > top) break;
            comp[p * i] = 1;
            if (i % p == 0) { mu[p * i] = 0; break; }
            mu[p * i] = -mu[i];
        }
    }
    vector<ll> h(top + 1, 0);
    for (int e = 1; e <= top; e++) {
        if (!mu[e]) continue;
        for (int d = e, k = 1; d <= top; d += e, k++)   // d = e * k, term mu(e) / k
            h[d] = (h[d] + (mu[e] > 0 ? inv[k] : MOD - inv[k])) % MOD;
    }
    ll total = 0;
    for (int d = 1; d <= top; d++) {
        if (!h[d]) continue;
        ll s = 0;
        for (int x = d; x <= top; x += d) if (cnt[x]) s = (s + (ll)cnt[x] * x) % MOD;
        total = (total + h[d] * (s * s % MOD)) % MOD;
    }
    ll ans = (total - self + MOD) % MOD * ((MOD + 1) / 2) % MOD;
    printf("%lld\n", ans);
}
