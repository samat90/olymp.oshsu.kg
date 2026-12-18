A visitor to Osh wants to walk from the bus station to Sulaiman-Too mountain. The city has `n` crossings numbered from 1 to `n` and `m` two-way streets. Each street joins two crossings and takes one minute to walk. The bus station is at crossing 1, and the way up the mountain starts at crossing `n`.

How many minutes does the walk take at best, and how many different shortest routes are there? A route is a sequence of streets; two routes are different if their sequences of streets differ.

## Input

The first line contains `n` and `m` (2 ≤ n ≤ 2·10⁵, 0 ≤ m ≤ 2·10⁵). Each of the next `m` lines contains two numbers `u` and `v` (1 ≤ u, v ≤ n, u ≠ v): a street between crossings `u` and `v`. Two crossings are joined by at most one street.

## Output

If the mountain cannot be reached, print `-1`. Otherwise print two numbers separated by a space: the least time in minutes and the number of shortest routes modulo 10⁹ + 7.

{{sample 1}}

{{sample 2}}

## Note

In the first example there are three 3-minute routes: 1 → 2 → 4 → 6, 1 → 3 → 4 → 6 and 1 → 3 → 5 → 6. In the second example crossings 1 and 4 are not connected.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 2000.
