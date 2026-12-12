// S(L) = 1 + a + ... + a^(L-1) mod m. Go through the bits of n from the top keeping S(L) and P = a^L:
// doubling S(2L) = S(L) * (1 + a^L), adding one term S(L + 1) = S(L) + a^L. Products via __int128.
#include <bits/stdc++.h>
using namespace std;
typedef unsigned long long ull;

ull mul(ull x, ull y, ull m) { return (unsigned __int128)x * y % m; }

int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ull a, n, m;
        scanf("%llu %llu %llu", &a, &n, &m);
        a %= m;
        ull S = 0, P = 1 % m;  // L = 0
        for (int bit = 62; bit >= 0; bit--) {
            S = (S + mul(S, P, m)) % m;
            P = mul(P, P, m);
            if (n >> bit & 1) {
                S = (S + P) % m;
                P = mul(P, a, m);
            }
        }
        printf("%llu\n", S);
    }
}
