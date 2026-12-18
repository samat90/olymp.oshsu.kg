A mobile shop delivers goods to `n` villages numbered from 1 to `n`. The villages are joined by `m` roads, and all of them are **one-way**: along the road `u → v` one can only drive from `u` to `v`. In village `i` the shop sells goods worth `a_i` som, but only on its first visit: the next time there are no buyers left.

The shop leaves its base in village 1 and must end the day at the warehouse in village `n`. It may drive as long as it likes and pass villages and roads many times. What is the largest possible revenue? Sales in villages 1 and `n` count too.

## Input

The first line contains `n` and `m` (2 ≤ n ≤ 10⁵, 0 ≤ m ≤ 2·10⁵). The second line contains `n` numbers `a_1, …, a_n` (0 ≤ a_i ≤ 10⁹). Each of the next `m` lines contains two numbers `u` and `v` (1 ≤ u, v ≤ n, u ≠ v): a road from village `u` to village `v`. The same road may be listed several times.

## Output

Print the largest revenue. If village `n` cannot be reached from village 1, print `-1`. The answer may not fit in a 32-bit type.

{{sample 1}}

{{sample 2}}

## Note

In the first example the shop drives 1 → 2 → 1 → 3 → 5 and earns 3 + 10 + 4 + 2 = 19. Village 4 pays the most, but no road leaves it, so the warehouse cannot be reached from there. In the second example no road leaves village 1.

## Scoring

20 tests, 5 points each. In 40 % of the tests n ≤ 2000 and m ≤ 4000.
