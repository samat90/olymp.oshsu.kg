At the Nooruz fair in Osh, Aibek and Bekzat play skittles. The skittles stand in `n` rows, row `i` has `L_i` skittles side by side. The players move in turn, Aibek first. In one move a player knocks down **one skittle** or **two neighbouring skittles** of one row. If the knocked skittles were not at the end, the row splits into two rows. The player who cannot move (no skittles left) loses.

Both play perfectly. How many winning first moves does Aibek have? A move is a choice of a row and of one skittle or a pair of neighbouring skittles in it; moves that knock down different skittles are different even if the rows after them are the same. If Aibek loses whatever he does, the answer is 0.

## Input

The first line contains `n` (1 ≤ n ≤ 10⁵). The second line contains `n` numbers `L_1, …, L_n` (1 ≤ L_i ≤ 10¹⁸).

## Output

Print the number of winning first moves. The answer may not fit into a 64-bit type.

{{sample 1}}

{{sample 2}}

{{sample 3}}

## Note

In the first sample only "knock down the middle skittle" wins: two rows of 2 remain, and Aibek then repeats Bekzat's moves in the other row. In the second sample the rows are equal, so Bekzat repeats Aibek's moves himself.

## Scoring

20 tests, 5 points each. In 20 % of the tests all L_i ≤ 300 and n ≤ 6.
