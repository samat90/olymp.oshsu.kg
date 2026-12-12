// count(x) = number of palindromes in [1, x]. All shorter lengths L give 9 * 10^(ceil(L/2) - 1) each;
// for the length of x the palindrome is fixed by its first half h: every half below x's half works,
// and x's own half works when its mirror does not exceed x. The largest palindrome <= r is found the same way.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
typedef unsigned long long ull;

ull pw[20];

ull mirror(ull half, int len) {  // the palindrome of length len whose first ceil(len/2) digits are half
    ull res = half, t = len % 2 ? half / 10 : half;
    while (t) res = res * 10 + t % 10, t /= 10;
    return res;
}

int digits(ull x) { int d = 0; while (x) d++, x /= 10; return d; }

ull count(ull x) {
    if (x == 0) return 0;
    int len = digits(x);
    ull total = 0;
    for (int L = 1; L < len; L++) total += 9 * pw[(L + 1) / 2 - 1];
    int h = (len + 1) / 2;
    ull half = x / pw[len - h];
    total += half - pw[h - 1];
    if (mirror(half, len) <= x) total++;
    return total;
}

ull largest(ull x) {  // the largest palindrome <= x (x >= 1)
    int len = digits(x);
    int h = (len + 1) / 2;
    ull half = x / pw[len - h];
    if (mirror(half, len) <= x) return mirror(half, len);
    if (half > pw[h - 1]) return mirror(half - 1, len);
    return pw[len - 1] - 1;  // 999...9 with one digit less
}

int main() {
    pw[0] = 1;
    for (int i = 1; i < 20; i++) pw[i] = pw[i - 1] * 10;
    int q;
    if (scanf("%d", &q) != 1) return 0;
    while (q--) {
        ull l, r;
        scanf("%llu %llu", &l, &r);
        ull c = count(r) - count(l - 1);
        if (c == 0) printf("0 -1\n");
        else printf("%llu %llu\n", c, largest(r));
    }
}
