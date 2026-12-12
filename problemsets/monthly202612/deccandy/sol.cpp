// floor(n / i) takes O(sqrt n) values; i runs over blocks [i, n / (n / i)] with the same quotient q.
// sum (n mod i) = sum (n - q * i) over the blocks, everything modulo 1e9+7 with __int128 for the products.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
const ll MOD = 1000000007;

int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll n;
        scanf("%lld", &n);
        ll bags = 0, rest = 0;
        for (ll i = 1; i <= n;) {
            ll q = n / i, j = n / q;
            ll cnt = j - i + 1;
            bags += q * cnt;
            __int128 sumi = (__int128)(i + j) * cnt / 2;  // i + ... + j
            __int128 r = (__int128)n * cnt - (__int128)q * sumi;  // sum of n mod t over the block, >= 0
            rest = (rest + (ll)(r % MOD)) % MOD;
            i = j + 1;
        }
        printf("%lld %lld\n", bags, rest);
    }
}
