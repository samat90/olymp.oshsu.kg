A craftswoman from Kochkor is embroidering a band of `n` ornament elements on a shyrdak. The band is written as a string `s`: every lowercase Latin letter is a kind of element. For the pattern to look even it has to repeat with step `k`: for every `i` from 1 to `n − k` the element in place `i` must be the same as the element in place `i + k`.

She may replace any element with an element of any other kind. What is the least number of replacements she needs? If several patterns need the least number of replacements, print the one whose string comes first in alphabetical order.

## Input

The first line contains `n` and `k` (1 ≤ k ≤ n ≤ 2·10⁵). The second line contains the string `s` of length `n` made of lowercase Latin letters.

## Output

Print the least number of replacements on the first line and the resulting band on the second.

{{sample 1}}

{{sample 2}}

## Note

In the first example places 3 and 6 must be equal, and now they hold `c` and `d`. One replacement is enough, and of the two options `abcabcab` and `abdabdab` the first comes earlier in alphabetical order.

In the second example the odd places hold `z`, `y`, `z`, so `y` becomes `z`. On the even places `z` and `x` occur once each, and it is better to keep `x`: the string `zxzxz` comes before `zzzzz`.

## Scoring

20 tests, 5 points each. In 50 % of the tests n ≤ 2000.
