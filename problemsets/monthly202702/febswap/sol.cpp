// The k-th occurrence of a letter in s goes to the k-th occurrence of that letter in t (crossing equal letters
// never helps). This gives the target position p[i] of every letter of s; the answer is the number of
// inversions of p, counted with a Fenwick tree.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    static char bs[200005], bt[200005];
    if (scanf("%200000s %200000s", bs, bt) != 2) return 0;
    int n = strlen(bs);
    if ((int)strlen(bt) != n) { puts("-1"); return 0; }
    vector<vector<int>> pos(26);
    for (int i = 0; i < n; i++) pos[bt[i] - 'a'].push_back(i);
    vector<int> ptr(26, 0), p(n);
    for (int i = 0; i < n; i++) {
        int c = bs[i] - 'a';
        if (ptr[c] == (int)pos[c].size()) { puts("-1"); return 0; }
        p[i] = pos[c][ptr[c]++];
    }
    vector<int> fen(n + 1, 0);
    ll inv = 0;
    for (int i = n - 1; i >= 0; i--) {  // count already placed elements with a smaller target
        for (int x = p[i]; x > 0; x -= x & -x) inv += fen[x];
        for (int x = p[i] + 1; x <= n; x += x & -x) fen[x]++;
    }
    printf("%lld\n", inv);
}
