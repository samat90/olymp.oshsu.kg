// 2-SAT: variable i is "band i plays on stage 1". A request "a on x or b on y" gives the implications
// not(a on x) -> (b on y) and not(b on y) -> (a on x). A set of requests can be met iff no band ends up in the
// same strongly connected component as its negation. Adding requests only removes options, so the answer is
// found by binary search over the number of first requests; each check is an iterative Tarjan in O(n + k).
#include <bits/stdc++.h>
using namespace std;

int n, m;
vector<array<int, 4>> req;

int lit(int band, int stage) { return 2 * (band - 1) + (stage == 1 ? 0 : 1); }

bool ok(int k) {
    int V = 2 * n;
    vector<int> head(V, -1), nxt(2 * k), to(2 * k);
    int ec = 0;
    auto add = [&](int u, int v) { to[ec] = v; nxt[ec] = head[u]; head[u] = ec++; };
    for (int i = 0; i < k; i++) {
        int p = lit(req[i][0], req[i][1]), q = lit(req[i][2], req[i][3]);
        add(p ^ 1, q);
        add(q ^ 1, p);
    }
    vector<int> idx(V, -1), low(V, 0), comp(V, -1), it(V), st, call;
    vector<char> on(V, 0);
    int timer = 0, cc = 0;
    for (int s = 0; s < V; s++) {
        if (idx[s] != -1) continue;
        call.push_back(s);
        idx[s] = low[s] = timer++;
        it[s] = head[s];
        st.push_back(s);
        on[s] = 1;
        while (!call.empty()) {
            int u = call.back();
            if (it[u] != -1) {
                int e = it[u];
                it[u] = nxt[e];
                int v = to[e];
                if (idx[v] == -1) {
                    idx[v] = low[v] = timer++;
                    it[v] = head[v];
                    st.push_back(v);
                    on[v] = 1;
                    call.push_back(v);
                } else if (on[v]) low[u] = min(low[u], idx[v]);
            } else {
                call.pop_back();
                if (!call.empty()) low[call.back()] = min(low[call.back()], low[u]);
                if (low[u] == idx[u]) {
                    while (true) {
                        int w = st.back();
                        st.pop_back();
                        on[w] = 0;
                        comp[w] = cc;
                        if (w == u) break;
                    }
                    cc++;
                }
            }
        }
    }
    for (int i = 0; i < n; i++) if (comp[2 * i] == comp[2 * i + 1]) return false;
    return true;
}

int main() {
    if (scanf("%d %d", &n, &m) != 2) return 0;
    req.resize(m);
    for (auto &r : req) if (scanf("%d %d %d %d", &r[0], &r[1], &r[2], &r[3]) != 4) return 0;
    int lo = 0, hi = m;   // ok(lo) is true
    while (lo < hi) {
        int mid = (lo + hi + 1) / 2;
        if (ok(mid)) lo = mid; else hi = mid - 1;
    }
    printf("%d\n", lo);
}
