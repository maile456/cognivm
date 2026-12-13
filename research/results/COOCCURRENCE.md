# Co-occurring API sensitivity

Post hoc comparison. W is the guaranteed count after one test file expires. N counts pairs before the edit. Wins compare full to greedy on W. Empty counts queries with no matching test after exclusion.

| Corpus | Source tests | Queries | Goals | Greedy W | Nominal W | Full W | Full N | Nominal N | Wins | Empty |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CogniVM | held out | 861 | 3729 | 1732 | 415 | 1752 | 2395 | 2461 | 20 | 0 |
| CogniVM | present | 861 | 3729 | 2018 | 38 | 2052 | 3251 | 3355 | 34 | 0 |
| Go | held out | 333 | 882 | 257 | 74 | 257 | 668 | 668 | 0 | 39 |
| Go | present | 333 | 882 | 288 | 16 | 288 | 881 | 881 | 0 | 0 |
