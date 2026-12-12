#include <bits/stdc++.h>
using namespace std;
struct Row { string name; int solved, pen; };
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<Row> a(n);
    for (auto &r : a) cin >> r.name >> r.solved >> r.pen;
    sort(a.begin(), a.end(), [](const Row &x, const Row &y) {
        if (x.solved != y.solved) return x.solved > y.solved;
        if (x.pen != y.pen) return x.pen < y.pen;
        return x.name < y.name;
    });
    string out;
    for (auto &r : a) out += r.name + '\n';
    fwrite(out.data(), 1, out.size(), stdout);
}
