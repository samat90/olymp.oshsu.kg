// Strongly connected components (iterative Kosaraju): inside a component the van can visit every village
// and come back, so a component is worth the sum of its villages. Components form a DAG; the second pass of
// Kosaraju numbers them in topological order, and a longest-path DP from the component of village 1 gives
// the best total for every component that can be reached. The answer is the value at the component of n.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<ll> a(n + 1);
    for (int i = 1; i <= n; i++) if (scanf("%lld", &a[i]) != 1) return 0;
    vector<vector<int>> g(n + 1), rg(n + 1);
    for (int i = 0; i < m; i++) {
        int u, v;
        if (scanf("%d %d", &u, &v) != 2) return 0;
        g[u].push_back(v);
        rg[v].push_back(u);
    }
    // first pass: finishing order on g
    vector<int> order, it(n + 1, 0);
    vector<char> seen(n + 1, 0);
    for (int s = 1; s <= n; s++) {
        if (seen[s]) continue;
        vector<int> st = {s};
        seen[s] = 1;
        while (!st.empty()) {
            int u = st.back();
            if (it[u] < (int)g[u].size()) {
                int v = g[u][it[u]++];
                if (!seen[v]) { seen[v] = 1; st.push_back(v); }
            } else {
                order.push_back(u);
                st.pop_back();
            }
        }
    }
    // second pass on the reversed graph in decreasing finishing time: components in topological order
    vector<int> comp(n + 1, -1);
    int k = 0;
    for (int i = n - 1; i >= 0; i--) {
        int s = order[i];
        if (comp[s] != -1) continue;
        vector<int> st = {s};
        comp[s] = k;
        while (!st.empty()) {
            int u = st.back();
            st.pop_back();
            for (int v : rg[u]) if (comp[v] == -1) { comp[v] = k; st.push_back(v); }
        }
        k++;
    }
    vector<ll> worth(k, 0);
    vector<vector<int>> members(k);
    for (int v = 1; v <= n; v++) { worth[comp[v]] += a[v]; members[comp[v]].push_back(v); }
    vector<ll> best(k, -1);
    best[comp[1]] = worth[comp[1]];
    for (int c = 0; c < k; c++) {
        if (best[c] < 0) continue;
        for (int u : members[c])
            for (int v : g[u])
                if (comp[v] != c) best[comp[v]] = max(best[comp[v]], best[c] + worth[comp[v]]);
    }
    printf("%lld\n", best[comp[n]]);
}
