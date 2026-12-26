# Evaluation results

Question set: 28 answerable and 5 unanswerable questions about this repository, written by me.
Small sample, so treat differences of one or two questions as noise.

## Baseline (before any changes)

Retrieval (right file in the top k chunks)

| mode | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| vector | 0.61 | 0.86 | 0.93 | 0.74 |
| keyword | 0.43 | 0.61 | 0.68 | 0.54 |
| hybrid | 0.61 | 0.79 | 0.82 | 0.71 |

Answers: 4/5 unanswerable questions refused, 27/28 answerable questions answered.
Citation check: 7/28, but the parser only understood [1], and the model often cites
with other bracket styles, so this number reflects a parsing bug and not answer quality.

## After fixing citation parsing

Database host: localhost | repository id: 2 | chunks: 135

Retrieval on 28 answerable questions (rank counts chunks)
mode        hit@1   hit@3   hit@5     MRR
vector       0.61    0.86    0.93    0.74
keyword      0.43    0.61    0.68    0.54
hybrid       0.61    0.79    0.82    0.71

Unanswerable questions correctly refused: 4/5
Answerable questions answered:            28/28
Answers citing an expected file:          22/28

## Keyword weight experiment

Setting	Right file in top 1	Top 3	Top 5	MRR
Hybrid, keyword weight 1.0 (before)	0.61	0.79	0.82	0.71
Hybrid, keyword weight 0.5	0.64	0.79	0.82	0.73
Hybrid, keyword weight 0.3	0.61	0.82	0.86	0.71
Vector search only	0.61	0.86	0.93	0.74

## Keyword weight experiment (28 questions)

| setting | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| vector only | 0.61 | 0.86 | 0.93 | 0.74 |
| hybrid, keyword weight 1.0 | 0.61 | 0.79 | 0.82 | 0.71 |
| hybrid, keyword weight 0.5 | 0.64 | 0.79 | 0.82 | 0.73 |
| hybrid, keyword weight 0.3 | 0.61 | 0.82 | 0.86 | 0.71 |

## Held-out check (8 new questions, written before the results)

| setting | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| vector only | 0.88 | 1.00 | 1.00 | 0.92 |
| keyword only | 0.12 | 0.25 | 0.88 | 0.32 |
| hybrid, keyword weight 1.0 | 0.38 | 0.75 | 1.00 | 0.60 |
| hybrid, keyword weight 0.3 | 0.50 | 0.88 | 1.00 | 0.72 |

Decision rule, fixed before the run: keep keyword weight 0.3 if hybrid matches or beats
vector-only at hit@5 on the held-out set. Result: tie at 1.00, so 0.3 is kept.

Caveats: the sets are small and written by me, so one question moves a score by 3.6 points
(28 questions) or 12.5 points (8 questions). Vector-only is equal to or ahead of hybrid on every
metric, so hybrid has not shown a measurable benefit on this repository. It is kept at a low
weight because exact identifier lookups are where embeddings are weakest, which these
questions barely test.

## Query expansion experiment (36 answerable questions, snippet checks on 8 of them)

| setting | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| vector, before | 0.50 | 0.78 | 0.89 | 0.65 |
| vector, after | 0.69 | 0.92 | 0.94 | 0.81 |
| hybrid, before | 0.53 | 0.78 | 0.81 | 0.64 |
| hybrid, after | 0.61 | 0.89 | 0.97 | 0.76 |

Decision rule, fixed before the run: keep query expansion if hybrid finds the answer chunk in the
top 5 for at least 7 of the 8 snippet questions (was 5) and the other 28 questions lose no more than
one top-5 hit (was 24). Result: 8 of 8 and about 27 of 28, so it is kept.

Caveats: small question sets written by me. Hybrid is ahead of vector only at hit@5, by one
question. Several rewrites contain wrong guesses (other frameworks, invented routes), which is
harmless because the original question stays in the search text.

## Query expansion: two runs (36 answerable questions, same code)

| | no rewrite | run A | run B |
|---|---|---|---|
| vector, right place in top 5 | 32/36 | 34/36 | 34/36 |
| hybrid, right place in top 5 | 29/36 | 35/36 | 31/36 |
| vector MRR | 0.65 | 0.81 | 0.73 |
| hybrid MRR | 0.64 | 0.76 | 0.73 |
| hybrid, snippet questions in top 5 | 5/8 | 8/8 | 7/8 |

Rule fixed in advance (at least 7 of 8 snippet questions in the top 5, other 28 lose at most one hit):
passed in both runs, so expansion is kept.
Caveat: rewrites come from an LLM and differ between runs, so hybrid swung between 31 and 35 of 36.
Differences of a few questions are noise. The answer-quality run was cut short by the Groq daily
request cap (100 a day on the free plan), so there are no answer numbers for this experiment.