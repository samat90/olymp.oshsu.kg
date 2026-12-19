There are `n` towns and villages between Osh and Bishkek, numbered from 1 to `n`: Osh is number 1 and Bishkek is number `n`. They are joined by `m` two-way roads, and driving along road `i` takes `c_i` minutes. Drivers always take a fastest route from Osh to Bishkek, and if there are several, any one of them.

The traffic police want to put checkpoints only where no driver can get past them: in the places that **every** fastest route passes through. Osh and Bishkek count too. Find all such places.

## Input

The first line contains `n` and `m` (2 ≤ n ≤ 2·10⁵, 1 ≤ m ≤ 2·10⁵). Each of the next `m` lines contains three numbers `u`, `v`, `c` (1 ≤ u, v ≤ n, u ≠ v, 1 ≤ c ≤ 10⁹): a road between places `u` and `v` that takes `c` minutes. Two places may be joined by several roads. Bishkek can be reached from Osh.

## Output

Print the number `k` of such places on the first line and their numbers in increasing order on the second.

{{sample 1}}

{{sample 2}}

## Note

In the first example the fastest routes are 1 → 2 → 3 → 5 → 6 and 1 → 4 → 3 → 5 → 6, both 10 minutes long. In the second example the road 1 → 3 takes as long as 1 → 2 → 3, so a checkpoint in place 2 can be bypassed.

## Scoring

20 tests, 5 points each. In 40 % of the tests n, m ≤ 1500.
