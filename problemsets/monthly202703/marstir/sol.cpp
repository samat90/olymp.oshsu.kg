// Take the largest stamina values first until the total reaches T.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    ll T;
    if (scanf("%d %lld", &n, &T) != 2) return 0;
    vector<ll> a(n);
    for (auto &x : a) scanf("%lld", &x);
    sort(a.rbegin(), a.rend());
    ll sum = 0;
    for (int i = 0; i < n; i++) {
        sum += a[i];
        if (sum >= T) { printf("%d\n", i + 1); return 0; }
    }
    printf("-1\n");
}
