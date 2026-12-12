// From the start the angle between the hands grows by 11/120 degree per second, so at second t it is
// 11 t / 120 (mod 360). The hands meet when 11 t = 43200 j, are perpendicular when 11 t = 10800 + 21600 j and
// opposite when 11 t = 21600 + 43200 j. Count such j with 11 t1 <= ... <= 11 t2.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

ll upto(ll x, ll c, ll p) {  // how many j >= 0 with c + p * j <= x
    return x < c ? 0 : (x - c) / p + 1;
}

ll between(ll a, ll b, ll c, ll p) { return upto(b, c, p) - upto(a - 1, c, p); }

int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll d1, d2;
        int h1, m1, s1, h2, m2, s2;
        scanf("%lld %d:%d:%d %lld %d:%d:%d", &d1, &h1, &m1, &s1, &d2, &h2, &m2, &s2);
        ll t1 = (d1 - 1) * 86400 + h1 * 3600 + m1 * 60 + s1;
        ll t2 = (d2 - 1) * 86400 + h2 * 3600 + m2 * 60 + s2;
        ll a = 11 * t1, b = 11 * t2;
        printf("%lld %lld %lld\n", between(a, b, 0, 43200), between(a, b, 10800, 21600),
               between(a, b, 21600, 43200));
    }
}
