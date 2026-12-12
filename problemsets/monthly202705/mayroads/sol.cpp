#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<int> deg(n + 1, 0);
    for (int i = 0; i < m; i++) {
        int a, b;
        scanf("%d %d", &a, &b);
        deg[a]++;
        deg[b]++;
    }
    int best = 1, isolated = 0;
    for (int v = 1; v <= n; v++) {
        if (deg[v] > deg[best]) best = v;
        if (deg[v] == 0) isolated++;
    }
    printf("%d %d %d\n", best, deg[best], isolated);
}
