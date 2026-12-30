Before New Year a bakery in Osh got an order for `m` samsas. The bakery has `n` tandyrs, and all of them start baking at moment 0. Tandyr `i` bakes samsas one at a time, and each one takes `t_i` minutes. After every `k_i` samsas in a row the tandyr has to be heated up again, which takes `c_i` minutes, and it bakes nothing during that time.

After how few minutes will at least `m` samsas be ready? A samsa that is done exactly at that moment counts as ready.

## Input

The first line contains `n` and `m` (1 ≤ n ≤ 2·10⁵, 1 ≤ m ≤ 10⁹). Each of the next `n` lines contains three numbers `t_i`, `k_i`, `c_i` (1 ≤ t_i, k_i ≤ 10⁹, 0 ≤ c_i ≤ 10⁹).

## Output

Print the least number of minutes. It may not fit in a 32-bit type.

{{sample 1}}

{{sample 2}}

## Note

In the first example the first tandyr has samsas ready at minutes 2, 4, 6, then heats up until minute 10 and has samsas ready at minutes 12, 14, 16, … The second tandyr has samsas ready at minutes 3, 6, 9, 12, … The seventh samsa is ready at minute 12.

In the second example two samsas are ready at minutes 1 and 2, then the tandyr heats up for 100 minutes, the next two are ready at minutes 103 and 104, it heats up for 100 more minutes, and the fifth one is ready at minute 205.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 2000 and m ≤ 2000.
