// Checks every pair (only for small n).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    ll L, R;
    scanf("%d %lld %lld", &n, &L, &R);
    vector<ll> a(n);
    for (auto &x : a) scanf("%lld", &x);
    ll res = 0;
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++)
            if (L <= a[i] + a[j] && a[i] + a[j] <= R) res++;
    printf("%lld\n", res);
}
