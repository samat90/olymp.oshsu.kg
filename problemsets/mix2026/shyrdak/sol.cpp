// Positions with the same remainder mod k must hold one letter. In every class keep the most frequent
// letter (the smallest one on a tie): fewest changes, and the smallest row among the best ones.
#include <bits/stdc++.h>
using namespace std;

int main() {
    int n, k;
    static char buf[200005];
    if (scanf("%d %d %200004s", &n, &k, buf) != 3) return 0;
    string s(buf);
    vector<array<int, 26>> cnt(k);
    for (auto &c : cnt) c.fill(0);
    for (int i = 0; i < n; i++) cnt[i % k][s[i] - 'a']++;
    long long changes = 0;
    string best(k, 'a');
    for (int r = 0; r < k; r++) {
        int size = 0, top = 0;
        for (int c = 0; c < 26; c++) {
            size += cnt[r][c];
            if (cnt[r][c] > cnt[r][top]) top = c;
        }
        best[r] = char('a' + top);
        changes += size - cnt[r][top];
    }
    for (int i = 0; i < n; i++) s[i] = best[i % k];
    printf("%lld\n%s\n", changes, s.c_str());
}
