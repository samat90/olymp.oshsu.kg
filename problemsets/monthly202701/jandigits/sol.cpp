// F(X) = sum of digit sums (base b) of 0..X, position by position. In position p (weight w = b^p) the digits
// run through blocks of w equal digits 0, 1, ..., b-1 that repeat every w*b numbers. Answer F(r) - F(l-1).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
typedef __int128 LL;

LL F(ll X, ll b) {
    if (X < 0) return 0;
    LL total = 0, n = (LL)X + 1;  // numbers 0..X
    for (LL w = 1; w <= X; w *= b) {
        LL period = w * b;
        LL full = n / period, rest = n % period;
        total += full * w * (b * (b - 1) / 2);
        LL q = rest / w, r = rest % w;  // digits 0..q-1 appear w times each, digit q appears r times
        total += w * (q * (q - 1) / 2) + q * r;
    }
    return total;
}

void print(LL x) {
    char s[50];
    int k = 0;
    if (x == 0) s[k++] = '0';
    while (x > 0) s[k++] = '0' + (int)(x % 10), x /= 10;
    while (k) putchar(s[--k]);
    putchar('\n');
}

int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll l, r, b;
        scanf("%lld %lld %lld", &l, &r, &b);
        print(F(r, b) - F(l - 1, b));
    }
}
