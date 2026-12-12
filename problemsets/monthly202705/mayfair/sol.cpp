// Root the tree at village 1. Iterative DFS gives an order where every parent comes before its children.
// f(1) = sum p_u * depth_u; moving the fair from a parent to its child c over a road of length w changes the
// total by w * (P - 2 * sub(c)), where sub(c) is the number of families in the subtree of c and P is the total.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    vector<ll> p(n + 1);
    ll P = 0;
    for (int i = 1; i <= n; i++) scanf("%lld", &p[i]), P += p[i];
    vector<int> eu(n - 1), ev(n - 1), ew(n - 1), start(n + 2, 0);
    for (int i = 0; i < n - 1; i++) {
        scanf("%d %d %d", &eu[i], &ev[i], &ew[i]);
        start[eu[i]]++;
        start[ev[i]]++;
    }
    for (int v = 1; v <= n + 1; v++) start[v] += start[v - 1];
    vector<int> to(2 * (n - 1) + 1), len(2 * (n - 1) + 1);
    for (int i = 0; i < n - 1; i++) {
        int a = --start[eu[i]];
        to[a] = ev[i], len[a] = ew[i];
        int b = --start[ev[i]];
        to[b] = eu[i], len[b] = ew[i];
    }
    vector<int> parent(n + 1, 0), pw(n + 1, 0), order;
    vector<ll> depth(n + 1, 0);
    order.reserve(n);
    vector<int> st = {1};
    parent[1] = -1;
    while (!st.empty()) {
        int v = st.back();
        st.pop_back();
        order.push_back(v);
        for (int j = start[v]; j < start[v + 1]; j++) {
            int u = to[j];
            if (u == parent[v]) continue;
            parent[u] = v, pw[u] = len[j], depth[u] = depth[v] + len[j];
            st.push_back(u);
        }
    }
    vector<ll> sub(p), f(n + 1, 0);
    for (int i = n - 1; i > 0; i--) sub[parent[order[i]]] += sub[order[i]];
    for (int v = 1; v <= n; v++) f[1] += p[v] * depth[v];
    for (int i = 1; i < n; i++) {
        int c = order[i];
        f[c] = f[parent[c]] + (ll)pw[c] * (P - 2 * sub[c]);
    }
    int best = 1;
    for (int v = 2; v <= n; v++)
        if (f[v] < f[best]) best = v;
    printf("%lld %d\n", f[best], best);
}
