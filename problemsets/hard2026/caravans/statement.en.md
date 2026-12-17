The roads near the Too-Ashuu pass form a grid: crossroads are the points `(x, y)` with integer coordinates, and from a crossroad one can go east to `(x + 1, y)` or north to `(x, y + 1)`.

`k` caravans leave the southern line from the points `(a_1, 0), …, (a_k, 0)`. On the northern line there are `k` gates: `(b_1, H), …, (b_k, H)`. Every caravan must reach some gate, and every gate receives exactly one caravan. Two caravans may not visit the same crossroad (at the start, on the way or at the end). Besides, `m` crossroads are closed and cannot be visited.

In how many ways can the routes of all caravans be chosen? Two ways differ if at least one caravan takes a different route. Print the answer modulo 998244353.

## Input

The first line contains `k`, `H`, `m` (1 ≤ k ≤ 100, 1 ≤ H ≤ 10⁵, 0 ≤ m ≤ 500). The second line contains `a_1 < a_2 < … < a_k`, the third `b_1 < b_2 < … < b_k` (all from 0 to 10⁵). Each of the next `m` lines is a closed crossroad `x y` (0 ≤ x ≤ 10⁵, 0 ≤ y ≤ H). The closed crossroads are distinct and differ from the starts and the gates.

## Output

Print the number of ways modulo 998244353.

{{sample 1}}

{{sample 2}}

{{sample 3}}

## Note

In the first sample the second caravan cannot pass the closed `(1, 1)` and the first cannot pass `(1, 0)`, where the second one stands, so one way remains: the first goes `(0, 0) → (0, 1) → (0, 2) → (1, 2)`, the second `(1, 0) → (2, 0) → (2, 1) → (2, 2)`.

## Scoring

20 tests, 5 points each. In 20 % of the tests k ≤ 3, H ≤ 4 and all coordinates are at most 6. In another 20 % k ≤ 50, H ≤ 1000 and all coordinates are at most 5000.
