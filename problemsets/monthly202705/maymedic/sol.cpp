// Multi-source BFS: all villages with a medical post start in the queue with distance 0.
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m, k;
    if (scanf("%d %d %d", &n, &m, &k) != 3) return 0;
    vector<int> dist(n + 1, -1), q;
    q.reserve(n);
    for (int i = 0; i < k; i++) {
        int s;
        scanf("%d", &s);
        dist[s] = 0;
        q.push_back(s);
    }
    vector<int> ea(m), eb(m), start(n + 2, 0), adj(2 * m);
    for (int i = 0; i < m; i++) {
        scanf("%d %d", &ea[i], &eb[i]);
        start[ea[i]]++;
        start[eb[i]]++;
    }
    for (int v = 1; v <= n + 1; v++) start[v] += start[v - 1];
    for (int i = 0; i < m; i++) {
        adj[--start[ea[i]]] = eb[i];
        adj[--start[eb[i]]] = ea[i];
    }
    for (size_t h = 0; h < q.size(); h++) {
        int v = q[h];
        for (int j = start[v]; j < start[v + 1]; j++) {
            int u = adj[j];
            if (dist[u] < 0) {
                dist[u] = dist[v] + 1;
                q.push_back(u);
            }
        }
    }
    string out;
    out.reserve(8 * n);
    for (int v = 1; v <= n; v++) {
        out += to_string(dist[v]);
        out += v == n ? '\n' : ' ';
    }
    fputs(out.c_str(), stdout);
}
