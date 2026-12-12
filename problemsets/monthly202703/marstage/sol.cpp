// Earliest finish first: sort by end, take a show when it starts at least d after the last taken one ends.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    ll d;
    if (scanf("%d %lld", &n, &d) != 2) return 0;
    vector<pair<ll, ll>> a(n);  // (end, start)
    for (auto &p : a) scanf("%lld %lld", &p.second, &p.first);
    sort(a.begin(), a.end());
    int cnt = 0;
    bool any = false;
    ll last = 0;
    for (auto &p : a) {
        if (!any || p.second >= last + d) {
            any = true;
            last = p.first;
            cnt++;
        }
    }
    printf("%d\n", cnt);
}
