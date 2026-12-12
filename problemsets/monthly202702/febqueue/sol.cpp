// The number of adjacent swaps that bubble sort makes equals the number of inversions i < j, a[i] > a[j].
// Counted by merge sort: when an element of the right half goes first, it jumps over the rest of the left half.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
vector<int> a, tmp;
ll sortCount(int l, int r) {  // [l, r)
    if (r - l < 2) return 0;
    int m = (l + r) / 2;
    ll res = sortCount(l, m) + sortCount(m, r);
    int i = l, j = m, k = l;
    while (i < m || j < r) {
        if (j == r || (i < m && a[i] <= a[j])) tmp[k++] = a[i++];
        else {
            res += m - i;
            tmp[k++] = a[j++];
        }
    }
    for (int t = l; t < r; t++) a[t] = tmp[t];
    return res;
}
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    a.resize(n);
    tmp.resize(n);
    for (auto &x : a) scanf("%d", &x);
    printf("%lld\n", sortCount(0, n));
}
