// Kahn's algorithm: a subject leaves the queue when all its required subjects are done, and its semester is
// one more than the latest semester among them. If some subject never leaves, the rules contain a cycle.
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<int> ea(m), eb(m), start(n + 2, 0), adj(m), indeg(n + 1, 0);
    for (int i = 0; i < m; i++) {
        scanf("%d %d", &ea[i], &eb[i]);
        start[ea[i]]++;
        indeg[eb[i]]++;
    }
    for (int v = 1; v <= n + 1; v++) start[v] += start[v - 1];
    for (int i = 0; i < m; i++) adj[--start[ea[i]]] = eb[i];
    vector<int> sem(n + 1, 1), q;
    q.reserve(n);
    for (int v = 1; v <= n; v++)
        if (indeg[v] == 0) q.push_back(v);
    for (size_t h = 0; h < q.size(); h++) {
        int v = q[h];
        for (int j = start[v]; j < start[v + 1]; j++) {
            int u = adj[j];
            sem[u] = max(sem[u], sem[v] + 1);
            if (--indeg[u] == 0) q.push_back(u);
        }
    }
    if ((int)q.size() < n) {
        puts("-1");
        return 0;
    }
    int total = *max_element(sem.begin() + 1, sem.end());
    vector<int> cnt(total + 1, 0);
    for (int v = 1; v <= n; v++) cnt[sem[v]]++;
    printf("%d %d\n", total, *max_element(cnt.begin(), cnt.end()));
}
