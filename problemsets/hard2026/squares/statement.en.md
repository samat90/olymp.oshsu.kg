A farmer from Uzgen divides his land into square fields. He can sow a plot of area `n` if it is made of exactly two square fields with integer sides: `n = x² + y²` with integers `x ≥ 0`, `y ≥ 0` (a field of side 0 means there is only one square).

For example, `5 = 1² + 2²` and `9 = 3² + 0²` fit, while `3`, `6` and `7` do not.

How many areas from 1 to `N` fit?

## Input

One integer `N` (1 ≤ N ≤ 10¹¹).

## Output

Print the number of integers `n` from 1 to `N` that can be written as `x² + y²`.

{{sample 1}}

{{sample 2}}

## Note

Up to 10 the areas 1, 2, 4, 5, 8, 9, 10 fit.

## Scoring

20 tests, 5 points each. In 30 % of the tests N ≤ 10⁶, in another 10 % N ≤ 10⁸.
