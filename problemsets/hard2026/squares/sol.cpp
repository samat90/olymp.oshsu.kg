// How many n in [1, N] are x^2 + y^2 (x, y >= 0)? f(n) = 1 iff every prime 3 mod 4 has an even exponent.
// f is multiplicative: Lucy's sieve counts primes in each class at every floor(N / i) (with the character
// mod 4, which is completely multiplicative), then the Min_25 recursion sums f over all n <= N.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

ll N, sq;
vector<ll> vals;          // all distinct floor(N / i), descending
vector<ll> g0, g1;        // primes <= v, and sum of chi(p) over primes <= v
vector<int> primes;
int cntv;

inline int idx(ll v) { return v <= sq ? cntv - (int)v : (int)(N / v) - 1; }

// numbers n in [2, v] with all prime factors >= primes[j] and f(n) = 1
ll S(ll v, int j) {
    if (v < 2 || (j < (int)primes.size() && primes[j] > v)) return 0;
    int id = idx(v);
    ll odd = g0[id] - 1;                    // odd primes <= v (v >= 2)
    ll good = 1 + (odd + g1[id]) / 2;      // 2 and the primes 1 mod 4 up to v
    ll before = 0;                          // the same for primes < primes[j]
    if (j > 0) {
        ll p = primes[j - 1];
        int id2 = idx(p);
        ll odd2 = g0[id2] - 1;
        before = 1 + (odd2 + g1[id2]) / 2;
    }
    ll res = good - before;
    for (int k = j; k < (int)primes.size() && (ll)primes[k] * primes[k] <= v; k++) {
        ll p = primes[k];
        bool bad = p % 4 == 3;
        ll pe = p;
        for (int e = 1; pe * p <= v; e++, pe *= p) {
            // f(p^e) * S(v / p^e, k + 1) + f(p^(e+1))
            if (!bad || e % 2 == 0) res += S(v / pe, k + 1);
            if (!bad || (e + 1) % 2 == 0) res += 1;
        }
    }
    return res;
}

int main() {
    scanf("%lld", &N);
    if (N < 2) { printf("%lld\n", N); return 0; }
    sq = sqrtl((long double)N);
    while (sq * sq > N) sq--;
    while ((sq + 1) * (sq + 1) <= N) sq++;
    for (ll i = 1; i <= N; i = N / (N / i) + 1) vals.push_back(N / i);
    cntv = vals.size();
    g0.resize(cntv); g1.resize(cntv);
    // lo[v] = value at v (v <= sq), hi[i] = value at N / i (i <= sq): no divisions by v in the index
    vector<ll> lo0(sq + 1), lo1(sq + 1), hi0(sq + 1), hi1(sq + 1);
    for (ll v = 1; v <= sq; v++) {
        lo0[v] = v - 1; lo1[v] = (v % 4 == 1 || v % 4 == 2 ? 1 : 0) - 1;
        ll w = N / v;
        hi0[v] = w - 1; hi1[v] = (w % 4 == 1 || w % 4 == 2 ? 1 : 0) - 1;
    }
    for (ll p = 2; p <= sq; p++) {
        if (lo0[p] == lo0[p - 1]) continue;   // not a prime
        primes.push_back((int)p);
        ll p2 = p * p;
        ll c0 = lo0[p - 1], c1 = lo1[p - 1];
        int chi = p == 2 ? 0 : (p % 4 == 1 ? 1 : -1);
        ll lim = min(sq, N / p2);
        ll w0 = N / p;
        for (ll i = 1; i <= lim; i++) {
            ll a0, a1;
            if (i * p <= sq) { a0 = hi0[i * p]; a1 = hi1[i * p]; }
            else { ll w = w0 / i; a0 = lo0[w]; a1 = lo1[w]; }
            hi0[i] -= a0 - c0;
            hi1[i] -= chi * (a1 - c1);
        }
        for (ll v = sq; v >= p2; v--) {
            ll w = v / p;
            lo0[v] -= lo0[w] - c0;
            lo1[v] -= chi * (lo1[w] - c1);
        }
    }
    for (int i = 0; i < cntv; i++) {
        ll v = vals[i];
        if (v <= sq) { g0[i] = lo0[v]; g1[i] = lo1[v]; }
        else { g0[i] = hi0[N / v]; g1[i] = hi1[N / v]; }
    }
    printf("%lld\n", S(N, 0) + 1);
}
