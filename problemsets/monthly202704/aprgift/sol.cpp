#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<int> t(n), c(m + 1), cnt(m + 1, 0);
    for (auto &x : t) scanf("%d", &x);
    int need = 0;
    for (int j = 1; j <= m; j++) { scanf("%d", &c[j]); if (c[j] > 0) need++; }
    int good = 0, bestLen = INT_MAX, bestL = -1, l = 0;
    for (int r = 0; r < n; r++) {
        int v = t[r];
        if (++cnt[v] == c[v]) good++;
        while (good == need) {
            if (r - l + 1 < bestLen) { bestLen = r - l + 1; bestL = l + 1; }
            int u = t[l++];
            if (cnt[u]-- == c[u]) good--;
        }
    }
    if (bestL < 0) printf("-1\n");
    else printf("%d %d\n", bestLen, bestL);
}
