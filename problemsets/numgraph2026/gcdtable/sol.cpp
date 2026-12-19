// gcd(i, j) = sum of phi(d) over d | gcd(i, j), so the table sum is sum over d of phi(d) * floor(N/d)^2.
// floor(N/d) takes O(sqrt N) values; on each block of equal values we need prefix sums of phi, Phi(v), at
// v = floor(N/k). They come from the identity sum_{d=1..v} Phi(floor(v/d)) = v(v+1)/2 (Du's sieve): Phi is
// sieved directly up to L ~ N^(2/3), larger values are memoized by k = N/v. Everything is modulo 1e9+7.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
const ll MOD = 1000000007, INV2 = 500000004;

ll N;
int L;
vector<int> small;   // Phi(v) mod MOD for v <= L
vector<ll> big;      // Phi(N / k) mod MOD for N / k > L, -1 if not known yet

ll tri(ll v) { v %= MOD; return v * ((v + 1) % MOD) % MOD * INV2 % MOD; }

ll Phi(ll v) {
    if (v <= L) return small[v];
    ll &res = big[N / v];
    if (res >= 0) return res;
    ll s = tri(v);
    for (ll d = 2, nd; d <= v; d = nd + 1) {
        ll q = v / d;
        nd = v / q;
        s = (s - (nd - d + 1) % MOD * Phi(q)) % MOD;
    }
    return res = (s + MOD) % MOD;
}

int main() {
    if (scanf("%lld", &N) != 1) return 0;
    L = (int)max<ll>(1000, min<ll>(N, (ll)pow((double)N, 2.0 / 3.0) * 1.2));
    vector<int> phi(L + 1), primes;
    vector<char> comp(L + 1, 0);
    phi[1] = 1;
    for (int i = 2; i <= L; i++) {
        if (!comp[i]) { primes.push_back(i); phi[i] = i - 1; }
        for (int p : primes) {
            if ((ll)p * i > L) break;
            comp[p * i] = 1;
            if (i % p == 0) { phi[p * i] = phi[i] * p; break; }
            phi[p * i] = phi[i] * (p - 1);
        }
    }
    small.assign(L + 1, 0);
    for (int i = 1; i <= L; i++) small[i] = (small[i - 1] + phi[i]) % MOD;
    big.assign(N / L + 2, -1);
    ll ans = 0, prev = 0;
    for (ll d = 1, nd; d <= N; d = nd + 1) {
        ll q = N / d;
        nd = N / q;
        ll cur = Phi(nd);
        ans = (ans + (cur - prev + MOD) % MOD * (q % MOD) % MOD * (q % MOD)) % MOD;
        prev = cur;
    }
    printf("%lld\n", ans);
}
