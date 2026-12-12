#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    long long total = 0, periods = 0, best = 0, run = 0;
    for (int i = 0; i < n; i++) {
        int t;
        scanf("%d", &t);
        if (t < 0) {
            total++;
            if (run == 0) periods++;
            run++;
            best = max(best, run);
        } else {
            run = 0;
        }
    }
    printf("%lld %lld %lld\n", total, periods, best);
}
