A truck driver carries a load from Osh to Naryn. There are `n` towns; Osh is town 1 and Naryn is town `n`. The towns are joined by `m` two-way roads, and for each road the fuel cost `w` of driving along it is known. The driver has `k` vouchers: a voucher pays all the fuel for one drive along a road, so that drive costs nothing. Each voucher can be used once, and one drive takes at most one voucher.

What is the least amount the driver has to pay for fuel to get from Osh to Naryn?

## Input

The first line contains `n`, `m` and `k` (2 ≤ n ≤ 10⁵, 1 ≤ m ≤ 2·10⁵, 0 ≤ k ≤ 5). Each of the next `m` lines contains three numbers `u`, `v`, `w` (1 ≤ u, v ≤ n, u ≠ v, 1 ≤ w ≤ 10⁹): a road between towns `u` and `v` with fuel cost `w`. Two towns may be joined by several roads.

## Output

Print the least amount. If Naryn cannot be reached from Osh, print `-1`. The answer may not fit in a 32-bit type.

{{sample 1}}

{{sample 2}}

{{sample 3}}

## Note

In the first example the driver goes 1 → 2 → 4 and uses the voucher on the road that costs 100, paying only 5. Without vouchers (the second example) the route 1 → 3 → 4 for 60 is cheaper. In the third example no road leads to town 3.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 2000 and m ≤ 4000.
