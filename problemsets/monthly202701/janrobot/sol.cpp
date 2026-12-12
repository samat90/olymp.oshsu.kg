// Walk from the start remembering the step at which each cell was first visited. After at most n*m steps a
// cell repeats: the path is a tail of mu cells followed by a cycle of lam cells.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<string> g(n);
    static char buf[1 << 12];
    for (int i = 0; i < n; i++) scanf("%s", buf), g[i] = buf;
    int r, c;
    ll k;
    scanf("%d %d %lld", &r, &c, &k);
    r--, c--;
    vector<int> when(n * m, -1), order;
    order.reserve(n * m);
    int cur = r * m + c;
    while (when[cur] < 0) {
        when[cur] = order.size();
        order.push_back(cur);
        int x = cur / m, y = cur % m;
        char ch = g[x][y];
        if (ch == 'U') x = (x + n - 1) % n;
        else if (ch == 'D') x = (x + 1) % n;
        else if (ch == 'L') y = (y + m - 1) % m;
        else y = (y + 1) % m;
        cur = x * m + y;
    }
    ll mu = when[cur], lam = (ll)order.size() - mu;
    ll pos, distinct;
    if (k < mu + lam) pos = k, distinct = k + 1;
    else pos = mu + (k - mu) % lam, distinct = mu + lam;
    int cell = order[pos];
    printf("%d %d %lld\n", cell / m + 1, cell % m + 1, distinct);
}
