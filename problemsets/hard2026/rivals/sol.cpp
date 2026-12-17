// Offline dynamic connectivity: every edge lives on a segment of moments, the segments are put into a
// segment tree over time, and a DFS over the tree keeps a DSU with parities (union by size, no path
// compression) that is rolled back on the way up. A union that closes an odd cycle makes the whole
// subtree non-bipartite.
#include <bits/stdc++.h>
using namespace std;

int n, q;
vector<int> par, sz, pr;            // parent, size, parity to parent
vector<vector<pair<int,int>>> seg;
struct Op { int b, a; int oddBefore; bool merged; };
vector<Op> st;
int comps, odd;                     // components, number of active conflicts
vector<int> outC; vector<char> outB;

pair<int,int> find(int v) { int p = 0; while (par[v] != v) { p ^= pr[v]; v = par[v]; } return {v, p}; }

void add(int node, int l, int r, int ql, int qr, pair<int,int> e) {
    if (qr <= l || r <= ql) return;
    if (ql <= l && r <= qr) { seg[node].push_back(e); return; }
    int m = (l + r) / 2;
    add(2 * node, l, m, ql, qr, e); add(2 * node + 1, m, r, ql, qr, e);
}

void unite(int u, int v) {
    auto [a, pa] = find(u); auto [b, pb] = find(v);
    if (a == b) {
        st.push_back({-1, -1, odd, false});
        if (pa == pb) odd++;
        return;
    }
    if (sz[a] < sz[b]) { swap(a, b); swap(pa, pb); }
    st.push_back({b, a, odd, true});
    par[b] = a; pr[b] = pa ^ pb ^ 1; sz[a] += sz[b]; comps--;
}

void rollback(size_t to) {
    while (st.size() > to) {
        Op o = st.back(); st.pop_back();
        odd = o.oddBefore;
        if (o.merged) { par[o.b] = o.b; pr[o.b] = 0; sz[o.a] -= sz[o.b]; comps++; }
    }
}

void dfs(int node, int l, int r) {
    size_t mark = st.size();
    for (auto &e : seg[node]) unite(e.first, e.second);
    if (r - l == 1) { outC[l] = comps; outB[l] = odd == 0; }
    else { int m = (l + r) / 2; dfs(2 * node, l, m); dfs(2 * node + 1, m, r); }
    rollback(mark);
}

int main() {
    if (scanf("%d %d", &n, &q) != 2) return 0;
    map<pair<int,int>, int> since;
    seg.assign(4 * q + 4, {});
    for (int i = 0; i < q; i++) {
        char c; int u, v;
        if (scanf(" %c %d %d", &c, &u, &v) != 3) return 0;
        if (u > v) swap(u, v);
        if (c == '+') since[{u, v}] = i;
        else { add(1, 0, q, since[{u, v}], i, {u, v}); since.erase({u, v}); }
    }
    for (auto &[e, t] : since) add(1, 0, q, t, q, e);
    par.resize(n + 1); sz.assign(n + 1, 1); pr.assign(n + 1, 0);
    iota(par.begin(), par.end(), 0);
    comps = n; odd = 0;
    outC.assign(q, 0); outB.assign(q, 0);
    dfs(1, 0, q);
    string out;
    for (int i = 0; i < q; i++) { out += to_string(outC[i]); out += ' '; out += outB[i] ? '1' : '0'; out += '\n'; }
    fputs(out.c_str(), stdout);
}
