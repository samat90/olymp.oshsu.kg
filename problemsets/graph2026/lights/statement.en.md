The Alay valley has `n` villages numbered from 1 to `n`, and every one of them needs electricity. A small power station can be built in village `i` for `c_i` som. There are also `m` possible power lines: a line between villages `a` and `b` costs `w` som. A village has power if it has a station or if a village with a station can be reached from it along built lines.

What is the least amount needed so that every village has power?

## Input

The first line contains `n` and `m` (1 ≤ n ≤ 10⁵, 0 ≤ m ≤ 2·10⁵). The second line contains `n` numbers `c_1, …, c_n` (1 ≤ c_i ≤ 10⁹). Each of the next `m` lines contains three numbers `a`, `b`, `w` (1 ≤ a, b ≤ n, a ≠ b, 1 ≤ w ≤ 10⁹): a possible line between villages `a` and `b` that costs `w`. Two villages may have several possible lines between them.

## Output

Print the least amount. It may not fit in a 32-bit type.

{{sample 1}}

{{sample 2}}

## Note

In the first example a station is built in village 2 (1 som) with lines 1 — 2 and 2 — 3 (2 and 3 som), and village 4 gets its own station for 10 som, which is cheaper than the line for 20. The total is 16. In the second example there are no lines, so every village needs a station.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 2000 and m ≤ 4000.
