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

