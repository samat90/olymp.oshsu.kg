// Binary search on the length L: if some substring of length L occurs twice, so does one of length L - 1.
// Check for a fixed L: polynomial hashes modulo 2^61 - 1 of all windows, sort them and look for equal
// neighbours. For the answer length count the groups of equal hashes of size >= 2.
#include <bits/stdc++.h>
using namespace std;
typedef unsigned long long ull;
const ull MOD = (1ULL << 61) - 1;
ull mulmod(ull a, ull b) {
    __uint128_t c = (__uint128_t)a * b;
    ull r = (ull)(c & MOD) + (ull)(c >> 61);
    if (r >= MOD) r -= MOD;
    return r;
}
int n;
vector<ull> h, pw, w;
ull sub(int i, int L) {  // hash of s[i, i + L)
    ull r = h[i + L] + MOD - mulmod(h[i], pw[L]);
    return r >= MOD ? r - MOD : r;
}
void windows(int L) {
    w.resize(n - L + 1);
    for (int i = 0; i + L <= n; i++) w[i] = sub(i, L);
    sort(w.begin(), w.end());
}
bool repeats(int L) {
    windows(L);
    for (size_t i = 1; i < w.size(); i++)
        if (w[i] == w[i - 1]) return true;
    return false;
}
int main() {
    static char buf[200005];
    if (scanf("%200000s", buf) != 1) return 0;
    n = strlen(buf);
    mt19937_64 rng(chrono::steady_clock::now().time_since_epoch().count());
    ull base = rng() % (MOD - 1000) + 500;
    h.assign(n + 1, 0);
    pw.assign(n + 1, 1);
    for (int i = 0; i < n; i++) {
        h[i + 1] = (mulmod(h[i], base) + (ull)(buf[i] - 'a' + 1)) % MOD;
        pw[i + 1] = mulmod(pw[i], base);
    }
    int lo = 0, hi = n - 1;  // lo always repeats (length 0 counts as repeating)
    while (lo < hi) {
        int mid = (lo + hi + 1) / 2;
        if (repeats(mid)) lo = mid;
        else hi = mid - 1;
    }
    if (lo == 0) { puts("0 0"); return 0; }
    windows(lo);
    long long groups = 0;
    for (size_t i = 0; i < w.size();) {
        size_t j = i;
        while (j < w.size() && w[j] == w[i]) j++;
        if (j - i >= 2) groups++;
        i = j;
    }
    printf("%d %lld\n", lo, groups);
}
