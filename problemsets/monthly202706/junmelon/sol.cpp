#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    // take: best sum where the current stall is sold to; skip: best sum where it is not.
    long long take = 0, skip = 0;
    for (int i = 0; i < n; i++) {
        long long a;
        scanf("%lld", &a);
        long long nt = skip + a;
        long long ns = max(take, skip);
        take = nt;
        skip = ns;
    }
    printf("%lld\n", max(take, skip));
}
