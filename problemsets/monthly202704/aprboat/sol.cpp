#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int n;
vector<ll> a;
ll countAtMost(ll X) {  // pairs i < j with a[i] + a[j] <= X
    ll res = 0;
    int i = 0, j = n - 1;
    while (i < j) {
        if (a[i] + a[j] <= X) { res += j - i; i++; }
        else j--;
    }
    return res;
}
int main() {
    ll L, R;
    if (scanf("%d %lld %lld", &n, &L, &R) != 3) return 0;
    a.resize(n);
    for (auto &x : a) scanf("%lld", &x);
    sort(a.begin(), a.end());
    printf("%lld\n", countAtMost(R) - countAtMost(L - 1));
}
