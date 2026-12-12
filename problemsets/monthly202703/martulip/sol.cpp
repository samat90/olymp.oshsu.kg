// 2D difference array -> cell values (2D prefix sum), then 2D prefix sums of the cells -> every a x b window.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
static char buf[1 << 25];
int bufLen = 0, bufPos = 0;
inline int readChar() {
    if (bufPos == bufLen) { bufLen = fread(buf, 1, sizeof buf, stdin); bufPos = 0; if (bufLen <= 0) return -1; }
    return buf[bufPos++];
}
inline ll readInt() {
    int c = readChar();
    while (c != '-' && (c < '0' || c > '9')) c = readChar();
    bool neg = c == '-';
    if (neg) c = readChar();
    ll x = 0;
    while (c >= '0' && c <= '9') x = x * 10 + (c - '0'), c = readChar();
    return neg ? -x : x;
}
int main() {
    int n = readInt(), m = readInt(), q = readInt(), a = readInt(), b = readInt();
    int W = m + 2;
    vector<ll> D((size_t)(n + 2) * W, 0);
    auto at = [&](int i, int j) -> ll & { return D[(size_t)i * W + j]; };
    for (int k = 0; k < q; k++) {
        int r1 = readInt(), c1 = readInt(), r2 = readInt(), c2 = readInt();
        ll v = readInt();
        at(r1, c1) += v;
        at(r1, c2 + 1) -= v;
        at(r2 + 1, c1) -= v;
        at(r2 + 1, c2 + 1) += v;
    }
    // two passes of 2D prefix sums: the first gives cell values, the second gives rectangle sums
    for (int pass = 0; pass < 2; pass++)
        for (int i = 1; i <= n; i++)
            for (int j = 1; j <= m; j++)
                at(i, j) += at(i - 1, j) + at(i, j - 1) - at(i - 1, j - 1);
    // rows 0 and columns 0 stay zero; row n+1 and column m+1 are never read by the passes or the windows
    ll best = LLONG_MIN, cnt = 0;
    for (int i = a; i <= n; i++)
        for (int j = b; j <= m; j++) {
            ll s = at(i, j) - at(i - a, j) - at(i, j - b) + at(i - a, j - b);
            if (s > best) best = s, cnt = 1;
            else if (s == best) cnt++;
        }
    printf("%lld %lld\n", best, cnt);
}
