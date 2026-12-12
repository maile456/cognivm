# Measured results

1611 queries, 1188 from CogniVM and 423 from the Go standard library. N = usable pairs now. W = minimum pairs surviving one test-file loss. Next = surviving pairs after actual file changes in the next project revision. Counts are summed over queries. W/T/L compares full against each row on W only.

| Selector | Project W | Project N | Next | Go W | Go N | W/T/L (all) |
|---|---:|---:|---:|---:|---:|---:|
| v1.5.0 L2 | 2096 | 4149 | 2226 | 740 | 2168 | 702/909/0 |
| FTS5 BM25 | 2459 | 5102 | 2782 | 774 | 2255 | 498/1113/0 |
| TF-IDF | 2349 | 4890 | 2632 | 773 | 2235 | 545/1066/0 |
| Pair greedy | 3117 | 5534 | 2943 | 816 | 2313 | 36/1575/0 |
| HiGHS | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| nominal | 2305 | 5684 | 3031 | 651 | 2316 | 775/836/0 |
| single | 2665 | 5658 | 3051 | 672 | 2316 | 516/1095/0 |
| named | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| enumerate | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| full | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |

Requested pairs across project queries = 6714. Next excludes the final snapshot and covers 6093 requested pairs. External requests = 2331.

## Cost across all queries

| Selector | p50 ms | p95 ms | mean bytes | mean cl100k tokens | mean states |
|---|---:|---:|---:|---:|---:|
| v1.5.0 L2 | 3.226 | 7.404 | 13933.1 | 4380.6 | — |
| FTS5 BM25 | 2.961 | 4.670 | 13865.1 | 4374.8 | — |
| TF-IDF | 7.999 | 13.842 | 13842.6 | 4369.6 | — |
| Pair greedy | 2.351 | 6.630 | 10549.2 | 3308.7 | — |
| HiGHS | 21.402 | 44.877 | 10351.6 | 3248.9 | — |
| nominal | 1.326 | 5.014 | 9839.0 | 3096.8 | 96.5 |
| single | 0.915 | 1.563 | 10073.8 | 3169.6 | 37.7 |
| named | 1.853 | 11.862 | 10351.6 | 3248.9 | 145.5 |
| enumerate | 3.969 | 16.982 | 10351.6 | 3248.9 | 96.5 |
| full | 1.729 | 5.988 | 10351.6 | 3248.9 | 96.5 |

## Sensitivity of W

| Group | Queries | Full | Pair greedy | Nominal | Full vs greedy W/T/L |
|---|---:|---:|---:|---:|---:|
| budget 8192 | 537 | 973 | 954 | 682 | 19/518/0 |
| budget 16384 | 537 | 1413 | 1397 | 1051 | 16/521/0 |
| budget 32768 | 537 | 1583 | 1582 | 1223 | 1/536/0 |
| seed 451 | 537 | 1314 | 1309 | 936 | 5/532/0 |
| seed 1729 | 537 | 1323 | 1304 | 979 | 19/518/0 |
| seed 2026 | 537 | 1332 | 1320 | 1041 | 12/525/0 |
| source d4c33c6f | 18 | 0 | 0 | 0 | 0/18/0 |
| source 82cd1101 | 27 | 0 | 0 | 0 | 0/27/0 |
| source 493afe39 | 27 | 0 | 0 | 0 | 0/27/0 |
| source 7d95c9c5 | 27 | 0 | 0 | 0 | 0/27/0 |
| source 711962cd | 27 | 40 | 40 | 4 | 0/27/0 |
| source e85b0a67 | 27 | 40 | 40 | 3 | 0/27/0 |
| source 40c8a4ff | 45 | 108 | 107 | 77 | 1/44/0 |
| source b55f9e66 | 45 | 108 | 106 | 77 | 2/43/0 |
| source 8fbf05e4 | 45 | 113 | 112 | 64 | 1/44/0 |
| source f4603210 | 45 | 113 | 112 | 64 | 1/44/0 |
| source a6925a08 | 45 | 112 | 111 | 64 | 1/44/0 |
| source 81b47e59 | 45 | 114 | 114 | 83 | 0/45/0 |
| source f84a8433 | 45 | 114 | 114 | 83 | 0/45/0 |
| source 02787a9d | 63 | 156 | 155 | 119 | 1/62/0 |
| source 0507bfac | 72 | 204 | 202 | 151 | 2/70/0 |
| source ec6c8752 | 81 | 251 | 248 | 214 | 3/78/0 |
| source 5551b750 | 90 | 301 | 290 | 237 | 11/79/0 |
| source efb88c51 | 99 | 314 | 312 | 246 | 2/97/0 |
| source 627cef1a | 99 | 342 | 340 | 277 | 2/97/0 |
| source ae7c18d5 | 108 | 354 | 350 | 263 | 4/104/0 |
| source f91d90f9 | 108 | 369 | 364 | 279 | 5/103/0 |
| source bytes | 117 | 315 | 315 | 276 | 0/117/0 |
| source math | 99 | 36 | 36 | 0 | 0/99/0 |
| source path | 18 | 9 | 9 | 9 | 0/18/0 |
| source slices | 63 | 189 | 189 | 159 | 0/63/0 |
| source sort | 27 | 24 | 24 | 18 | 0/27/0 |
| source strings | 99 | 243 | 243 | 189 | 0/99/0 |
