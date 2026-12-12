// Day number from a date and back (the 400-year Gregorian cycle has 146097 days), all in 64 bits.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

ll to_days(ll y, ll m, ll d) {
    y -= m <= 2;
    ll era = (y >= 0 ? y : y - 399) / 400;
    ll yoe = y - era * 400;
    ll doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    ll doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe;
}

void from_days(ll z, ll &y, ll &m, ll &d) {
    ll era = (z >= 0 ? z : z - 146096) / 146097;
    ll doe = z - era * 146097;
    ll yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    y = yoe + era * 400;
    ll doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    ll mp = (5 * doy + 2) / 153;
    d = doy - (153 * mp + 2) / 5 + 1;
    m = mp < 10 ? mp + 3 : mp - 9;
    y += m <= 2;
}

int main() {
    int q;
    if (scanf("%d", &q) != 1) return 0;
    while (q--) {
        int d, m, y;
        ll k;
        scanf("%d.%d.%d %lld", &d, &m, &y, &k);
        ll Y, M, D;
        from_days(to_days(y, m, d) + k, Y, M, D);
        printf("%02lld.%02lld.%lld\n", D, M, Y);
    }
}
