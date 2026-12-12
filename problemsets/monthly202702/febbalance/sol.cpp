// Balance = vowels - consonants on a prefix. A substring (l, r] is balanced iff the prefix balances at l and r
// are equal: count pairs of equal balances, and for the longest one remember the first prefix with each balance.
#include <bits/stdc++.h>
using namespace std;
int main() {
    static char buf[200005];
    if (scanf("%200000s", buf) != 1) return 0;
    int n = strlen(buf);
    vector<long long> cnt(2 * n + 1, 0);
    vector<int> first(2 * n + 1, -1);
    int b = n;  // balance shifted by n
    cnt[b] = 1;
    first[b] = 0;
    long long total = 0;
    int best = 0;
    for (int i = 1; i <= n; i++) {
        char ch = buf[i - 1];
        bool vowel = ch == 'a' || ch == 'e' || ch == 'i' || ch == 'o' || ch == 'u';
        b += vowel ? 1 : -1;
        total += cnt[b];
        cnt[b]++;
        if (first[b] < 0) first[b] = i;
        else best = max(best, i - first[b]);
    }
    printf("%lld %d\n", total, best);
}
