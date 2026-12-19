Minibuses run on `n` routes from the terminal by the Osh bazaar. At 6:00 in the morning the first minibuses of all routes leave together, and after that a minibus of route `i` leaves every `a_i` minutes.

For every pair of routes the dispatcher writes down how many minutes after 6:00 their minibuses first leave together again. Find the sum of all the numbers written down.

## Input

The first line contains `n` (2 ≤ n ≤ 2·10⁵). The second line contains `n` numbers `a_1, …, a_n` (1 ≤ a_i ≤ 10⁶). Different routes may have the same interval.

## Output

Print the sum of the least common multiples `lcm(a_i, a_j)` over all pairs `i < j` modulo `10⁹ + 7`.

{{sample 1}}

{{sample 2}}

## Note

In the first example the pairs give 12, 12 and 6. In the second: lcm(5, 5) = 5, lcm(5, 10) = 10 twice, lcm(5, 7) = 35 twice and lcm(10, 7) = 70.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 3000.
