#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int T;
    if (scanf("%d", &T) != 1) return 0;
    while (T--) {
        ll n, x;
        scanf("%lld %lld", &n, &x);
        ll lo = 1, hi = n, cnt = 0;
        while (true) {
            ll m = (lo + hi) / 2;
            cnt++;
            if (m == x) break;
            if (x < m) hi = m - 1; else lo = m + 1;
        }
        printf("%lld\n", cnt);
    }
}
