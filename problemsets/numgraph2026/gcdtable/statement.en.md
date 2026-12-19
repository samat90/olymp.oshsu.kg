A computer science teacher drew an `N × N` table on the board. In the cell where row `i` meets column `j` he wrote `gcd(i, j)`, the greatest common divisor of `i` and `j`. For example, for `N = 3` the table is:

```
1 1 1
1 2 1
1 1 3
```

Find the sum of all numbers in the table.

## Input

A single integer `N` (1 ≤ N ≤ 10¹⁰).

## Output

Print the sum of `gcd(i, j)` over all `1 ≤ i, j ≤ N` modulo `10⁹ + 7`.

{{sample 1}}

{{sample 2}}

## Scoring

20 tests, 5 points each. In 20 % of the tests N ≤ 2000, in another 20 % N ≤ 10⁷.
