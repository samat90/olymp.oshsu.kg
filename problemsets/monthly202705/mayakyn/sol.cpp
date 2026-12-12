// Every connected component must be 2-coloured (BFS); if an edge joins two vertices of one colour, the answer
// is -1. Each component can be flipped independently, so the larger side of every component goes to Osh.
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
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
    vector<int> col(n + 1, -1), q(n);
    long long answer = 0;
    for (int s = 1; s <= n; s++) {
        if (col[s] >= 0) continue;
        int head = 0, tail = 0, cnt[2] = {0, 0};
        col[s] = 0;
        q[tail++] = s;
        while (head < tail) {
            int v = q[head++];
            cnt[col[v]]++;
            for (int j = start[v]; j < start[v + 1]; j++) {
                int u = adj[j];
                if (col[u] < 0) {
                    col[u] = col[v] ^ 1;
                    q[tail++] = u;
                } else if (col[u] == col[v]) {
                    puts("-1");
                    return 0;
                }
            }
        }
        answer += max(cnt[0], cnt[1]);
    }
    printf("%lld\n", answer);
}
