// DP over (days, prefix): best[j][i] = smallest possible longest day when the first i stages take exactly j days.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n, k;
    scanf("%d %d", &n, &k);
    vector<ll> a(n), pre(n + 1, 0);
    for (int i = 0; i < n; i++) { scanf("%lld", &a[i]); pre[i + 1] = pre[i] + a[i]; }
    const ll INF = LLONG_MAX;
    vector<vector<ll>> best(k + 1, vector<ll>(n + 1, INF));
    best[0][0] = 0;
    for (int j = 1; j <= k; j++)
        for (int i = 1; i <= n; i++)
            for (int p = j - 1; p < i; p++)
                if (best[j - 1][p] != INF)
                    best[j][i] = min(best[j][i], max(best[j - 1][p], pre[i] - pre[p]));
    ll D = INF;
    for (int j = 1; j <= k; j++) D = min(D, best[j][n]);
    int fewest = 0;
    for (int j = 1; j <= n && !fewest; j++) {
        // can n stages be done in exactly j days with every day <= D?
        vector<char> ok(n + 1, 0), nxt(n + 1, 0);
        ok[0] = 1;
        for (int t = 0; t < j; t++) {
            fill(nxt.begin(), nxt.end(), 0);
            for (int p = 0; p <= n; p++) if (ok[p])
                for (int i = p + 1; i <= n && pre[i] - pre[p] <= D; i++) nxt[i] = 1;
            ok = nxt;
        }
        if (ok[n]) fewest = j;
    }
    printf("%lld %d\n", D, fewest);
}
