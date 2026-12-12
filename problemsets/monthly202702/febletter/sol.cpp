#include <bits/stdc++.h>
using namespace std;
int main() {
    string s;
    cin >> s;
    long long cnt[26] = {0};
    for (char c : s) cnt[c - 'a']++;
    int distinct = 0, best = 0;
    for (int c = 0; c < 26; c++) {
        if (cnt[c] > 0) distinct++;
        if (cnt[c] > cnt[best]) best = c;
    }
    printf("%d %c %lld\n", distinct, 'a' + best, cnt[best]);
}
