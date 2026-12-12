// x can be laid out as a rectangle with both sides >= 2 in exactly one way iff x has 3 or 4 divisors:
// x = p^2, x = p^3 or x = p * q (p, q different primes). Linear sieve with the smallest prime factor,
// then prefix counts.
#include <bits/stdc++.h>
using namespace std;

int main() {
    int q;
    if (scanf("%d", &q) != 1) return 0;
    vector<int> L(q), R(q);
    int N = 1;
    for (int i = 0; i < q; i++) scanf("%d %d", &L[i], &R[i]), N = max(N, R[i]);
    vector<int> spf(N + 1, 0), primes;
    for (int i = 2; i <= N; i++) {
        if (!spf[i]) spf[i] = i, primes.push_back(i);
        for (int p : primes) {
            if (p > spf[i] || (long long)p * i > N) break;
            spf[p * i] = p;
        }
    }
    vector<int> pre(N + 1, 0);
    for (int x = 2; x <= N; x++) {
        int good = 0;
        int p = spf[x], y = x / p;
        if (y > 1) {
            if (spf[y] == y) good = 1;                          // p * q or p^2
            else if (y == p * p) good = 1;                      // p^3
        }
        pre[x] = pre[x - 1] + good;
    }
    for (int i = 0; i < q; i++) printf("%d\n", pre[R[i]] - pre[L[i] - 1]);
}
