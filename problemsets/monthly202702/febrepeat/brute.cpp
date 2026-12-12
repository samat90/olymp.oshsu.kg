// O(n^2) table of longest common prefixes of suffixes i and j, kept two rows at a time (only for small n).
#include <bits/stdc++.h>
using namespace std;
int main() {
    string s;
    cin >> s;
    int n = s.size();
    int best = 0;
    {
        vector<int> nxt(n + 2, 0), cur(n + 2, 0);
        for (int i = n - 1; i >= 0; i--) {
            for (int j = n - 1; j > i; j--) {
                cur[j] = s[i] == s[j] ? nxt[j + 1] + 1 : 0;
                best = max(best, cur[j]);
            }
            swap(cur, nxt);
        }
    }
    if (best == 0) { cout << "0 0" << endl; return 0; }
    vector<char> mark(n, 0);
    vector<int> nxt(n + 2, 0), cur(n + 2, 0);
    for (int i = n - 1; i >= 0; i--) {
        for (int j = n - 1; j > i; j--) {
            cur[j] = s[i] == s[j] ? nxt[j + 1] + 1 : 0;
            if (cur[j] >= best) mark[i] = mark[j] = 1;
        }
        swap(cur, nxt);
    }
    set<string> found;
    for (int i = 0; i < n; i++)
        if (mark[i]) found.insert(s.substr(i, best));
    cout << best << ' ' << found.size() << endl;
}
