// Two prefix arrays: total visitors and the number of crowded days among the first i days.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n, q;
    ll k;
    if (scanf("%d %d %lld", &n, &q, &k) != 3) return 0;
    vector<ll> S(n + 1, 0);
    vector<int> M(n + 1, 0);
    for (int i = 1; i <= n; i++) {
        ll c;
        scanf("%lld", &c);
        S[i] = S[i - 1] + c;
        M[i] = M[i - 1] + (c >= k);
    }
    string out;
    char buf[64];
    while (q--) {
        int l, r;
        scanf("%d %d", &l, &r);
        snprintf(buf, sizeof buf, "%lld %d\n", S[r] - S[l - 1], M[r] - M[l - 1]);
        out += buf;
    }
    fputs(out.c_str(), stdout);
}
