#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    // best[j]: most apples on a path to the cell of the current row in column j, -1 if it cannot be reached.
    vector<long long> best(m, -1);
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < m; j++) {
            int a;
            scanf("%d", &a);
            if (a < 0) { best[j] = -1; continue; }
            long long from = -1;
            if (i == 0 && j == 0) from = 0;
            if (i > 0) from = max(from, best[j]);
            if (j > 0) from = max(from, best[j - 1]);
            best[j] = from < 0 ? -1 : from + a;
        }
    }
    printf("%lld\n", best[m - 1]);
}
