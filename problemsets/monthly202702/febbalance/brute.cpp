// Every substring is checked directly by counting its vowels (only for small n).
#include <bits/stdc++.h>
using namespace std;
int main() {
    string s;
    cin >> s;
    int n = s.size();
    long long total = 0;
    int best = 0;
    for (int l = 0; l < n; l++) {
        int vow = 0, con = 0;
        for (int r = l; r < n; r++) {
            if (string("aeiou").find(s[r]) != string::npos) vow++;
            else con++;
            if (vow == con) {
                total++;
                best = max(best, r - l + 1);
            }
        }
    }
    cout << total << ' ' << best << endl;
}
