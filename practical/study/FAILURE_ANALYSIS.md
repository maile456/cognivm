# LongMemEval-S failure strata

This is a failure-strata diagnostic over frozen retrieval traces. Strata are selector-visible proxies derived from question type and question wording. The public corpora do not annotate typed corrections, revocations, or habits, so these rows cannot establish performance on those semantics.

| Proxy stratum | n | BM25 | StemBM25 | LatestCue | Register | Register vs StemBM25 |
|---|---:|---:|---:|---:|---:|---:|
| `temporal_update` | 214 | 166/214 (77.6%) | 169/214 (79.0%) | 169/214 (79.0%) | 169/214 (79.0%) | +0 |
| `correction_or_update` | 149 | 144/149 (96.6%) | 144/149 (96.6%) | 144/149 (96.6%) | 144/149 (96.6%) | +0 |
| `habit_or_preference` | 54 | 44/54 (81.5%) | 45/54 (83.3%) | 45/54 (83.3%) | 45/54 (83.3%) | +0 |
| `multi_hop` | 300 | 232/300 (77.3%) | 239/300 (79.7%) | 239/300 (79.7%) | 239/300 (79.7%) | +0 |
| `negation_or_withdrawal` | 4 | 2/4 (50.0%) | 2/4 (50.0%) | 2/4 (50.0%) | 2/4 (50.0%) | +0 |
| `other` | 47 | 47/47 (100.0%) | 47/47 (100.0%) | 47/47 (100.0%) | 47/47 (100.0%) | +0 |

## Concrete Register misses

### `temporal_update`
- `6d550036` gold=[6, 16, 24, 39] register@5=[35, 6, 27, 45, 5] question=How many projects have I led or am currently leading?
- `gpt4_2f8be40d` gold=[6, 9, 41] register@5=[9, 14, 6, 15, 17] question=How many weddings have I attended in this year?
- `gpt4_7fce9456` gold=[22, 28, 29, 35, 39] register@5=[22, 28, 39, 35, 43] question=How many properties did I view before making an offer on the townhouse in the Brookside neighborhood?
- `d682f1a2` gold=[8, 27, 41] register@5=[20, 41, 25, 8, 18] question=How many different types of food delivery services have I used recently?
- `7024f17c` gold=[4, 22, 26] register@5=[22, 26, 5, 30, 41] question=How many hours of jogging and yoga did I do last week?
### `correction_or_update`
- `gpt4_ab202e7f` gold=[4, 10, 29, 34, 43] register@5=[4, 44, 10, 43, 24] question=How many kitchen items did I replace or fix?
- `bc149d6b` gold=[9, 10] register@5=[9, 35, 40, 26, 7] question=What is the total weight of the new feed I purchased in the past two months?
- `0977f2af` gold=[20, 39] register@5=[39, 30, 7, 5, 43] question=What new kitchen gadget did I invest in before getting the Air Fryer?
- `ceb54acb` gold=[29] register@5=[26, 33, 12, 0, 15] question=In our previous chat, you suggested 'sexual compulsions' and a few other options for alternative terms for certain behaviors. Can you remind me what the other four options were?
- `58470ed2` gold=[37] register@5=[34, 21, 40, 1, 20] question=I was going through our previous conversation about The Library of Babel, and I wanted to confirm - what did Borges say about the center and circumference of the Library?
### `habit_or_preference`
- `c4a1ceb8` gold=[3, 21, 31, 48] register@5=[3, 31, 44, 24, 48] question=How many different types of citrus fruits have I used in my cocktail recipes?
- `d682f1a2` gold=[8, 27, 41] register@5=[20, 41, 25, 8, 18] question=How many different types of food delivery services have I used recently?
- `gpt4_31ff4165` gold=[13, 14, 28, 30, 40] register@5=[30, 13, 40, 9, 41] question=How many health-related devices do I use in a day?
- `06878be2` gold=[35] register@5=[8, 9, 20, 43, 24] question=Can you suggest some accessories that would complement my current photography setup?
- `32260d93` gold=[37] register@5=[34, 38, 29, 30, 18] question=Can you recommend a show or movie for me to watch tonight?
### `multi_hop`
- `6d550036` gold=[6, 16, 24, 39] register@5=[35, 6, 27, 45, 5] question=How many projects have I led or am currently leading?
- `gpt4_59c863d7` gold=[1, 32, 40, 43] register@5=[1, 32, 36, 43, 9] question=How many model kits have I worked on or bought?
- `gpt4_f2262a51` gold=[2, 5, 12] register@5=[36, 2, 11, 1, 9] question=How many different doctors did I visit?
- `c4a1ceb8` gold=[3, 21, 31, 48] register@5=[3, 31, 44, 24, 48] question=How many different types of citrus fruits have I used in my cocktail recipes?
- `gpt4_2f8be40d` gold=[6, 9, 41] register@5=[9, 14, 6, 15, 17] question=How many weddings have I attended in this year?
### `negation_or_withdrawal`
- `1a1907b4` gold=[5] register@5=[17, 29, 31, 4, 32] question=I've been thinking about making a cocktail for an upcoming get-together, but I'm not sure which one to choose. Any suggestions?
- `0bc8ad93` gold=[8, 11, 20] register@5=[8, 9, 11, 19, 17] question=I mentioned visiting a museum two months ago. Did I visit with a friend or not?

## Interpretation

The Register is a state projection layered on the same StemBM25 evidence. In this corpus it changes ranking only when a cue-derived record overlaps the query. A tie with StemBM25 means the public benchmark did not expose typed state-transition evidence, not that the mechanism has been shown useless. Any claim about withdrawal or forgetting requires a dedicated labeled protocol.

## Structured workflow strata

The public datasets do not label typed developer-memory transitions. The separate
structured replay therefore reports the product mechanism on its intended input
contract, rather than presenting these rows as a public-benchmark result. Counts
below are copied from `practical/study/TRIALS.md` and the checked-in
`practical/workflows.jsonl`.

| Stratum | Register | Matched control | What this isolates |
|---|---:|---:|---|
| `expired` | 6/6 exact, 0 contaminated | LastWrite 5/6, 1 contaminated | TTL removes temporary state |
| `scope` | 6/6 exact, 0 contaminated | NoScope 1/6, 5 contaminated | Explicit scope prevents cross-project leakage |
| `stale` | 3/3 exact, 0 contaminated | LastWrite 0/3, 3 contaminated | Stale values are removed after correction |
| `correction` | 6/6 exact, 0 contaminated | Summary 4/6, 2 contaminated | Explicit correction supersedes prior value |
| `one-shot` | 0/3 | LastWrite 3/3 | Requires repeated or explicit evidence |
| `implicit-change` | 0/2 | LastWrite 2/2 | Lexical structured-input boundary |

The last two rows are failure cases, not hidden wins. They show that the
current register does not infer a durable preference from a single natural
language statement or from an implicit paraphrased change. The claim supported
by this replay is scoped state correctness under explicit events, with a
measured lexical boundary. It is not a claim of universal retrieval
superiority.

# LoCoMo failure strata

This is a failure-strata diagnostic over frozen retrieval traces. Strata are selector-visible proxies derived from question type and question wording. The public corpora do not annotate typed corrections, revocations, or habits, so these rows cannot establish performance on those semantics.

| Proxy stratum | n | BM25 | StemBM25 | LatestCue | Register | Register vs StemBM25 |
|---|---:|---:|---:|---:|---:|---:|
| `temporal_update` | 423 | 369/423 (87.2%) | 371/423 (87.7%) | 371/423 (87.7%) | 371/423 (87.7%) | +0 |
| `correction_or_update` | 69 | 56/69 (81.2%) | 55/69 (79.7%) | 55/69 (79.7%) | 55/69 (79.7%) | +0 |
| `habit_or_preference` | 93 | 74/93 (79.6%) | 78/93 (83.9%) | 79/93 (84.9%) | 79/93 (84.9%) | +1 |
| `multi_hop` | 326 | 85/326 (26.1%) | 99/326 (30.4%) | 99/326 (30.4%) | 99/326 (30.4%) | +0 |
| `negation_or_withdrawal` | 6 | 5/6 (83.3%) | 5/6 (83.3%) | 5/6 (83.3%) | 5/6 (83.3%) | +0 |
| `other` | 710 | 630/710 (88.7%) | 638/710 (89.9%) | 638/710 (89.9%) | 638/710 (89.9%) | +0 |

## Concrete Register misses

### `temporal_update`
- `0/6` gold=[1] register@5=[13, 17, 8, 3, 5] question=When is Melanie planning on going camping?
- `0/10` gold=[2] register@5=[0, 3, 9, 15, 11] question=How long has Caroline had her current group of friends for?
- `0/35` gold=[8] register@5=[9, 3, 0, 12, 7] question=When did Melanie go camping in July?
- `0/47` gold=[2, 11] register@5=[11, 4, 10, 18, 8] question=Who supports Caroline when she has a negative experience?
- `0/49` gold=[11] register@5=[9, 7, 4, 3, 0] question=When did Caroline and Melanie go to a pride fesetival together?
### `correction_or_update`
- `0/65` gold=[10, 15] register@5=[2, 15, 13, 9, 5] question=What are some changes Caroline has faced during her transition journey?
- `2/107` gold=[16] register@5=[30, 11, 2, 23, 20] question=What new activity did Maria start recently, as mentioned on 3 June, 2023?
- `4/95` gold=[7] register@5=[20, 6, 21, 14, 25] question=What new activity has Tim started learning in August 2023?
- `5/13` gold=[8] register@5=[27, 23, 17, 2, 3] question=When did Audrey move to a new place?
- `5/40` gold=[3, 13, 22] register@5=[10, 4, 3, 22, 8] question=What is a good place for dogs to run around freely and meet new friends?
### `habit_or_preference`
- `0/2` gold=[0] register@5=[12, 3, 6, 8, 4] question=What fields would Caroline be likely to pursue in her educaton?
- `0/19` gold=[3, 5] register@5=[8, 17, 14, 9, 7] question=What do Melanie's kids like?
- `1/2` gold=[0] register@5=[1, 5, 4, 9, 8] question=How do Jon and Gina both like to destress?
- `3/14` gold=[6] register@5=[15, 26, 19, 21, 25] question=What nickname does Nate use for Joanna?
- `3/56` gold=[4, 25] register@5=[1, 23, 12, 0, 4] question=What animal do both Nate and Joanna like?
### `multi_hop`
- `0/7` gold=[1, 2] register@5=[15, 8, 4, 11, 3] question=What is Caroline's relationship status?
- `0/14` gold=[2, 3] register@5=[3, 6, 0, 5, 4] question=Would Caroline still want to pursue counseling as a career if she hadn't received support growing up?
- `0/15` gold=[0, 4, 8] register@5=[4, 14, 18, 3, 12] question=What activities does Melanie partake in?
- `0/18` gold=[3, 5, 7] register@5=[9, 17, 5, 8, 3] question=Where has Melanie camped?
- `0/19` gold=[3, 5] register@5=[8, 17, 14, 9, 7] question=What do Melanie's kids like?
### `negation_or_withdrawal`
- `5/26` gold=[9, 11, 15, 17] register@5=[21, 13, 3, 2, 9] question=What is the biggest stressor in Andrew's life besides not being able to hike frequently?
### `other`
- `0/4` gold=[0] register@5=[12, 10, 15, 16, 2] question=What is Caroline's identity?
- `0/42` gold=[9] register@5=[10, 14, 15, 6, 13] question=Would Melanie be more interested in going to a national park or a theme park?
- `0/75` gold=[17] register@5=[7, 9, 2, 18, 3] question=How many children does Melanie have?
- `0/95` gold=[3] register@5=[7, 15, 16, 9, 17] question=What did Melanie and her family do while camping?
- `0/141` gold=[16] register@5=[13, 15, 8, 4, 11] question=What does Caroline's drawing symbolize for her?

## Interpretation

The Register is a state projection layered on the same StemBM25 evidence. In this corpus it changes ranking only when a cue-derived record overlaps the query. A tie with StemBM25 means the public benchmark did not expose typed state-transition evidence, not that the mechanism has been shown useless. Any claim about withdrawal or forgetting requires a dedicated labeled protocol.
