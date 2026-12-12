// Exchange the empty bottles in batches: k empties give one full bottle, as many times at once as possible.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    ll n, k;
    if (scanf("%lld %lld", &n, &k) != 2) return 0;
    ll total = n, empty = n;
    while (empty >= k) {
        ll full = empty / k;
        total += full;
        empty = empty % k + full;
    }
    printf("%lld %lld\n", total, empty);
}
