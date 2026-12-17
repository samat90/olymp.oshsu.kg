There are `n` pupils at a summer camp on Issyk-Kul, numbered from 1 to `n`. Rivalries appear between some pairs and may later end. At every moment the counsellors want to know two things:

- how many **groups** there are: two pupils are in one group if a chain of rivalries connects them;
- whether everybody can be split into **two teams** so that any two rivals are in different teams.

You are given a log of `q` events. The event `+ u v` means pupils `u` and `v` became rivals, `- u v` means their rivalry ended. After every event print the answer.

## Input

The first line contains `n` and `q` (2 ≤ n ≤ 10⁵, 1 ≤ q ≤ 2·10⁵). Each of the next `q` lines is an event `+ u v` or `- u v` (1 ≤ u, v ≤ n, u ≠ v). A `+` is given only for a pair that is not rivals at the moment, a `-` only for a pair that is.

## Output

Print `q` lines. Line `i` contains two numbers separated by a space: the number of groups after event `i`, and 1 if the split into two teams is possible, otherwise 0.

{{sample 1}}

## Note

After the third event pupils 1, 2, 3 are pairwise rivals, so two teams are impossible. After the fifth the triangle is broken and the split exists again.

## Scoring

20 tests, 5 points each. In 40 % of the tests n, q ≤ 5000.
