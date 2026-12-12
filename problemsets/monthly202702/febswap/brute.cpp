// Breadth-first search over all strings reachable from s by swaps of neighbours (only for n <= 8).
#include <bits/stdc++.h>
using namespace std;
int main() {
    string s, t;
    cin >> s >> t;
    unordered_map<string, int> dist;
    queue<string> q;
    dist[s] = 0;
    q.push(s);
    while (!q.empty()) {
        string u = q.front();
        q.pop();
        int d = dist[u];
        if (u == t) { cout << d << endl; return 0; }
        for (size_t i = 0; i + 1 < u.size(); i++) {
            string v = u;
            swap(v[i], v[i + 1]);
            if (!dist.count(v)) { dist[v] = d + 1; q.push(v); }
        }
    }
    cout << -1 << endl;
}
