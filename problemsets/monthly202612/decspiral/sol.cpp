// Ring k = max(|x|, |y|) holds the numbers (2k-1)^2 + 1 ... (2k+1)^2; inside the ring there are four sides
// of 2k cells: right (going up), top (going left), left (going down), bottom (going right).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

ll number(ll x, ll y) {
    ll k = max(llabs(x), llabs(y));
    if (k == 0) return 1;
    ll base = (2 * k - 1) * (2 * k - 1);
    if (x == k && y > -k) return base + (y + k);
    if (y == k) return base + 2 * k + (k - x);
    if (x == -k) return base + 4 * k + (k - y);
    return base + 6 * k + (x + k);
}

ll isqrt(ll v) {
    ll r = (ll)sqrtl((long double)v);
    while (r * r > v) r--;
    while ((r + 1) * (r + 1) <= v) r++;
    return r;
}

void cell(ll v, ll &x, ll &y) {
    if (v == 1) { x = y = 0; return; }
    ll s = isqrt(v - 1);              // smallest odd 2k+1 with (2k+1)^2 >= v
    ll k = (s + 1) / 2;               // (2k-1)^2 < v <= (2k+1)^2
    ll t = v - (2 * k - 1) * (2 * k - 1);  // 1 .. 8k
    if (t <= 2 * k) { x = k; y = t - k; }
    else if (t <= 4 * k) { y = k; x = k - (t - 2 * k); }
    else if (t <= 6 * k) { x = -k; y = k - (t - 4 * k); }
    else { y = -k; x = (t - 6 * k) - k; }
}

int main() {
    int q;
    if (scanf("%d", &q) != 1) return 0;
    while (q--) {
        int type;
        scanf("%d", &type);
        if (type == 1) {
            ll x, y;
            scanf("%lld %lld", &x, &y);
            printf("%lld\n", number(x, y));
        } else {
            ll v, x, y;
            scanf("%lld", &v);
            cell(v, x, y);
            printf("%lld %lld\n", x, y);
        }
    }
}
