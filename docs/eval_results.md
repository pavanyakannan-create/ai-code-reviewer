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

(add the new numbers here)