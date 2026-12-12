// lcm(a, b) can be far above 10^18, so it is computed in __int128 and capped at n + 1.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll n, a, b;
        scanf("%lld %lld %lld", &n, &a, &b);
        __int128 l = (__int128)(a / __gcd(a, b)) * b;
        ll both = l > n ? 0 : n / (ll)l;
        ll red = n / a - both, blue = n / b - both;
        printf("%lld %lld %lld %lld\n", red, blue, both, n - red - blue - both);
    }
}
