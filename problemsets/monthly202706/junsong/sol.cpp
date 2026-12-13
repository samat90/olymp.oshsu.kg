#include <bits/stdc++.h>
using namespace std;
static char s[5005], t[5005];
int main() {
    if (scanf("%5004s %5004s", s, t) != 2) return 0;
    int n = strlen(s), m = strlen(t);
    // prev[j], cur[j]: fewest edits between the first i (i - 1 for prev) letters of s and the first j letters of t.
    vector<int> prev(m + 1), cur(m + 1);
    for (int j = 0; j <= m; j++) prev[j] = j;
    for (int i = 1; i <= n; i++) {
        cur[0] = i;
        for (int j = 1; j <= m; j++) {
            int best = prev[j - 1] + (s[i - 1] != t[j - 1]);
            best = min(best, prev[j] + 1);
            best = min(best, cur[j - 1] + 1);
            cur[j] = best;
        }
        swap(prev, cur);
    }
    printf("%d\n", prev[m]);
}
