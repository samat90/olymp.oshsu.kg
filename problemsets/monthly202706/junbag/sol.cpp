#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, W;
    if (scanf("%d %d", &n, &W) != 2) return 0;
    // best[c]: most use of the items seen so far with total weight at most c.
    vector<long long> best(W + 1, 0);
    for (int i = 0; i < n; i++) {
        int w;
        long long v;
        scanf("%d %lld", &w, &v);
        for (int c = W; c >= w; c--) best[c] = max(best[c], best[c - w] + v);
    }
    printf("%lld\n", best[W]);
}
