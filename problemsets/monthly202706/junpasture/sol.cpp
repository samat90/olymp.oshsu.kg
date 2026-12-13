#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    vector<vector<long long>> d(n, vector<long long>(n));
    for (auto &row : d)
        for (auto &x : row) scanf("%lld", &x);
    // Passing through a pasture again is allowed, so first replace every time by the shortest way.
    for (int k = 0; k < n; k++)
        for (int i = 0; i < n; i++)
            for (int j = 0; j < n; j++) d[i][j] = min(d[i][j], d[i][k] + d[k][j]);
    const long long INF = LLONG_MAX / 4;
    // best[mask][v]: shortest way from pasture 0 that has visited the set mask (always with 0) and stands at v.
    vector<vector<long long>> best(1 << n, vector<long long>(n, INF));
    best[1][0] = 0;
    for (int mask = 1; mask < (1 << n); mask += 2)
        for (int v = 0; v < n; v++) {
            long long cur = best[mask][v];
            if (cur >= INF) continue;
            for (int u = 0; u < n; u++)
                if (!(mask >> u & 1)) {
                    long long &to = best[mask | 1 << u][u];
                    to = min(to, cur + d[v][u]);
                }
        }
    long long answer = INF;
    for (int v = 0; v < n; v++) answer = min(answer, best[(1 << n) - 1][v] + d[v][0]);
    printf("%lld\n", answer);
}
