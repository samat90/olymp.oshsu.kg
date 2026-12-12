#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll n, k, m;
        scanf("%lld %lld %lld", &n, &k, &m);
        ll cycle = n / __gcd(n, k);  // children on the path before it repeats
        ll q = m / cycle, r = m % cycle;
        ll got = min(m, cycle);
        if (r == 0) printf("%lld %lld %lld\n", got, q, cycle);
        else printf("%lld %lld %lld\n", got, q + 1, r);
    }
}
