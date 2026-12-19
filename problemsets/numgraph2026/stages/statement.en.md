`n` bands, numbered from 1 to `n`, play at the city festival in Osh. There are two stages: the big one (number 1) and the small one (number 2). Every band plays exactly once, on one of the stages.

The organizers received `m` requests from sponsors and go through them in order. A request `a x b y` means: "band `a` plays on stage `x` **or** band `b` plays on stage `y`" (both is fine too). The organizers accept requests as long as all accepted ones can be met at the same time, and stop at the first request after which this is no longer possible.

How many requests will be accepted?

## Input

The first line contains `n` and `m` (1 ≤ n ≤ 10⁵, 1 ≤ m ≤ 2·10⁵). Each of the next `m` lines contains a request: four numbers `a`, `x`, `b`, `y` (1 ≤ a, b ≤ n, x, y ∈ {1, 2}). Bands `a` and `b` may be the same.

## Output

Print the largest `k` such that the first `k` requests can be met at the same time.

{{sample 1}}

{{sample 2}}

## Note

In the first example the third request puts band 2 on the small stage; then the first one sends band 1 to the big stage and the second one sends band 3 to the small stage. The fifth request wants band 3 on the big stage, which is no longer possible. In the second example after three requests only "band 1 on the small stage, band 2 on the big one" is left, and the fourth request contradicts it.

## Scoring

20 tests, 5 points each. In 35 % of the tests n ≤ 14, in another 10 % n ≤ 2000 and m ≤ 4000.
