// Key of a word = its letters sorted (counting sort). Words are anagrams iff the keys are equal.
// Sort the keys and count equal runs: a run of length c gives one group and c(c-1)/2 pairs.
#include <bits/stdc++.h>
using namespace std;
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<string> keys(n);
    for (int i = 0; i < n; i++) {
        string w;
        cin >> w;
        int cnt[26] = {0};
        for (char c : w) cnt[c - 'a']++;
        string key;
        key.reserve(w.size());
        for (int c = 0; c < 26; c++) key.append(cnt[c], char('a' + c));
        keys[i] = move(key);
    }
    sort(keys.begin(), keys.end());
    long long groups = 0, pairs = 0;
    for (int i = 0; i < n;) {
        int j = i;
        while (j < n && keys[j] == keys[i]) j++;
        long long c = j - i;
        groups++;
        pairs += c * (c - 1) / 2;
        i = j;
    }
    printf("%lld %lld\n", groups, pairs);
}
