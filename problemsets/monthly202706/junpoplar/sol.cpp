#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    // tail[k]: the smallest last height of a strictly increasing choice of k + 1 poplars.
    vector<int> tail;
    for (int i = 0; i < n; i++) {
        int h;
        scanf("%d", &h);
        auto it = lower_bound(tail.begin(), tail.end(), h);
        if (it == tail.end()) tail.push_back(h);
        else *it = h;
    }
    printf("%d\n", (int)tail.size());
}
