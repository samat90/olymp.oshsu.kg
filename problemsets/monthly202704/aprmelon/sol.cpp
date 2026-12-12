#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, q;
    if (scanf("%d %d", &n, &q) != 2) return 0;
    vector<int> w(n);
    for (auto &x : w) scanf("%d", &x);
    sort(w.begin(), w.end());
    while (q--) {
        int l, r;
        scanf("%d %d", &l, &r);
        printf("%d\n", (int)(upper_bound(w.begin(), w.end(), r) - lower_bound(w.begin(), w.end(), l)));
    }
}
