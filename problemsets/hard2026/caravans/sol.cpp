// Lindstrom-Gessel-Viennot: the number of families of vertex-disjoint paths A_i -> B_i equals det(e(A_i, B_j)),
// and with the starts on the bottom line and the gates on the top line only the identity matching can be
// disjoint, so the determinant is the answer. e(P, Q) avoids the closed points: the paths through the first
// closed point on the way are subtracted (inclusion-exclusion over the points sorted by x, then y).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
const ll MOD = 998244353;

ll pw(ll b, ll e) { ll r = 1; b %= MOD; while (e) { if (e & 1) r = r * b % MOD; b = b * b % MOD; e >>= 1; } return r; }
vector<ll> fact, inv;
ll C(ll n, ll r) { return r < 0 || r > n || n < 0 ? 0 : fact[n] * inv[r] % MOD * inv[n - r] % MOD; }
ll ways(ll x1, ll y1, ll x2, ll y2) {   // monotone paths (right / up) from (x1, y1) to (x2, y2)
    if (x2 < x1 || y2 < y1) return 0;
    return C(x2 - x1 + y2 - y1, y2 - y1);
}

int main() {
    int k, m; ll H;
    if (scanf("%d %lld %d", &k, &H, &m) != 3) return 0;
    vector<ll> a(k), b(k);
    for (auto &x : a) scanf("%lld", &x);
    for (auto &x : b) scanf("%lld", &x);
    vector<pair<ll,ll>> p(m);
    for (auto &[x, y] : p) scanf("%lld %lld", &x, &y);
    sort(p.begin(), p.end());
    ll top = 0;
    for (ll x : a) top = max(top, x);
    for (ll x : b) top = max(top, x);
    int F = (int)(top + H + 5);
    fact.assign(F + 1, 1); inv.assign(F + 1, 1);
    for (int i = 1; i <= F; i++) fact[i] = fact[i - 1] * i % MOD;
    inv[F] = pw(fact[F], MOD - 2);
    for (int i = F; i > 0; i--) inv[i - 1] = inv[i] * i % MOD;
    sort(a.begin(), a.end()); sort(b.begin(), b.end());

    // M[i][j]: paths from (a_i, 0) to (b_j, H) that avoid every closed point
    vector<vector<ll>> M(k, vector<ll>(k));
    vector<ll> f(m);
    for (int i = 0; i < k; i++) {
        for (int o = 0; o < m; o++) {   // paths to closed point o with no closed point before it
            ll v = ways(a[i], 0, p[o].first, p[o].second);
            for (int r = 0; r < o; r++)
                if (f[r] && p[r].second <= p[o].second)
                    v = (v - f[r] * ways(p[r].first, p[r].second, p[o].first, p[o].second)) % MOD;
            f[o] = (v + MOD) % MOD;
        }
        for (int j = 0; j < k; j++) {
            ll v = ways(a[i], 0, b[j], H);
            for (int o = 0; o < m; o++)
                if (f[o]) v = (v - f[o] * ways(p[o].first, p[o].second, b[j], H)) % MOD;
            M[i][j] = (v + MOD) % MOD;
        }
    }
    // determinant by Gaussian elimination mod a prime
    ll det = 1;
    for (int c = 0; c < k; c++) {
        int piv = -1;
        for (int r = c; r < k; r++) if (M[r][c]) { piv = r; break; }
        if (piv < 0) { det = 0; break; }
        if (piv != c) { swap(M[piv], M[c]); det = (MOD - det) % MOD; }
        det = det * M[c][c] % MOD;
        ll iv = pw(M[c][c], MOD - 2);
        for (int r = c + 1; r < k; r++) {
            if (!M[r][c]) continue;
            ll t = M[r][c] * iv % MOD;
            for (int j = c; j < k; j++) M[r][j] = (M[r][j] - t * M[c][j]) % MOD, M[r][j] += M[r][j] < 0 ? MOD : 0;
        }
    }
    printf("%lld\n", det);
}
