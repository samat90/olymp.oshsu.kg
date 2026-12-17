// Kayles: a move knocks down one pin or two neighbouring pins of a row. The Grundy values of a row are
// periodic with period 12 from length 71 on, so a row of length up to 1e18 is handled through a table.
// A winning move turns the xor of all rows to zero: in row i the parts (a, M - a) must have
// g(a) xor g(M - a) = X xor g(L_i), where M = L_i - 1 (one pin) or L_i - 2 (two pins).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
typedef __int128 L;

const int T = 2000, LIM = 120;   // exact values up to T (the period is checked there), direct counting below LIM
int G[T + 1];

int g(ll x) { return x <= T ? G[x] : G[T - 11 + (int)((x - (T - 11)) % 12)]; }

// a in [0, M] with g(a) ^ g(M - a) == t
ll cnt(ll M, int t) {
    if (M < 0) return 0;
    if (M < 2 * LIM) {
        ll c = 0;
        for (ll a = 0; a <= M; a++) c += (g(a) ^ g(M - a)) == t;
        return c;
    }
    ll c = 0;
    for (ll a = 0; a < LIM; a++) c += (g(a) ^ g(M - a)) == t;           // left part small
    for (ll a = M - LIM + 1; a <= M; a++) c += (g(a) ^ g(M - a)) == t;  // right part small
    ll lo = LIM, hi = M - LIM;                                           // both parts periodic
    for (int r = 0; r < 12; r++) {
        // numbers in [lo, hi] that are r mod 12
        ll first = lo + ((r - lo % 12) % 12 + 12) % 12;
        if (first > hi) continue;
        ll k = (hi - first) / 12 + 1;
        if ((g(first) ^ g(M - first)) == t) c += k;
    }
    return c;
}

int main() {
    G[0] = 0;
    for (int n = 1; n <= T; n++) {
        vector<char> seen(64, 0);
        for (int a = 0; a <= n - 1; a++) seen[G[a] ^ G[n - 1 - a]] = 1;
        for (int a = 0; a <= n - 2; a++) seen[G[a] ^ G[n - 2 - a]] = 1;
        int m = 0;
        while (seen[m]) m++;
        G[n] = m;
    }
    for (int n = 71; n + 12 <= T; n++) assert(G[n] == G[n + 12]);
    int n;
    if (scanf("%d", &n) != 1) return 0;
    vector<ll> len(n);
    int X = 0;
    for (auto &x : len) { scanf("%lld", &x); X ^= g(x); }
    L total = 0;
    if (X)
        for (ll x : len) {
            int t = X ^ g(x);
            total += cnt(x - 1, t);
            total += cnt(x - 2, t);
        }
    string s;
    if (total == 0) s = "0";
    while (total > 0) { s += char('0' + (int)(total % 10)); total /= 10; }
    reverse(s.begin(), s.end());
    puts(s.c_str());
}
