#include <bits/stdc++.h>
using namespace std;
int main() {
    const long long MOD = 1000000007LL;
    int n, k;
    if (scanf("%d %d", &n, &k) != 2) return 0;
    vector<char> bad(n + 1, 0);
    for (int i = 0; i < k; i++) {
        int b;
        scanf("%d", &b);
        bad[b] = 1;
    }
    vector<long long> ways(n + 1, 0);
    ways[0] = 1;
    for (int i = 1; i <= n; i++) {
        if (bad[i]) continue;
        ways[i] = ways[i - 1];
        if (i >= 2) ways[i] = (ways[i] + ways[i - 2]) % MOD;
    }
    printf("%lld\n", ways[n]);
}
