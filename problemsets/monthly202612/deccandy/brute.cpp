// Straight loop over every i (only for small n).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int T;
    scanf("%d", &T);
    while (T--) {
        ll n;
        scanf("%lld", &n);
        ll bags = 0, rest = 0;
        for (ll i = 1; i <= n; i++) bags += n / i, rest = (rest + n % i) % 1000000007;
        printf("%lld %lld\n", bags, rest);
    }
}
