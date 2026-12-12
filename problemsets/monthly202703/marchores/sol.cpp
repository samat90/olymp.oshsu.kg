// Moore-Hodgson: process jobs by deadline, keep the chosen durations in a max-heap,
// and whenever the total exceeds the current deadline drop the longest chosen job.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
int main() {
    int n;
    if (scanf("%d", &n) != 1) return 0;
    vector<pair<ll, ll>> a(n);  // (deadline, duration)
    for (auto &p : a) scanf("%lld %lld", &p.second, &p.first);
    sort(a.begin(), a.end());
    priority_queue<ll> pq;
    ll sum = 0;
    for (auto &p : a) {
        pq.push(p.second);
        sum += p.second;
        if (sum > p.first) {
            sum -= pq.top();
            pq.pop();
        }
    }
    printf("%d\n", (int)pq.size());
}
