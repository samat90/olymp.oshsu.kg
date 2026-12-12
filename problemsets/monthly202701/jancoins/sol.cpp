// The minimum number of coins 1, k, k^2, ... that make n is the sum of the digits of n in base k.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll n, k;
        scanf("%lld %lld", &n, &k);
        ll coins = 0;
        while (n > 0) {
            coins += n % k;
            n /= k;
        }
        printf("%lld\n", coins);
    }
}
