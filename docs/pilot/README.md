# Retrieval pilot, 2026-12-25

Does section search (`kb.py`) help an AI agent more than reading whole Markdown files?
The pilot used 20 topics with `applies_to` versions and 30 questions: 13 direct, 6 with a version mismatch,
6 with conflicting evidence and 5 that the base does not cover.

## Result

Both methods answered all 30 questions correctly, so this set cannot show which one is more accurate.
Section search read less text; whole files were better at finding the topic from the user's raw wording.

| Agent answers | Whole files | Sections |
|---|---|---|
| Correct answers | 30/30 | 30/30 |
| Said "not covered" when it was not | 5/5 | 5/5 |
| Citations that exist and support the answer | 72/72 | 84/84 |
| Claims supported by the cited sections | 182/199 (91%) | 210/218 (96%) |
| Text read per question, estimated tokens | 3,280, plus 23,400 once per session for `INDEX.md` | 2,140 |

| Search with the raw question, 25 covered questions | Whole files | Sections |
|---|---|---|
| Right topic first | 18 | 19 |
| A right topic in the top 5 | 25 | 22 |
| Recall@5 | 0.92 | 0.83 |
| Precision@5 | 0.24 | 0.22 |
| Text of the 5 results, estimated tokens | 13,570 | 2,580 |

- Section search missed questions 2, 8 and 14 as typed. The agents still found the topics, because they
  searched for engineering terms, as [AGENTS.md](../../AGENTS.md) says to do.
- It gave a strong match for one of the 5 uncovered questions: a strong match does not prove coverage.
- Precision@5 is low by design: most questions have one or two right topics.

## Method

- One AI agent wrote the questions and answer keys from the topics. A second one reviewed all 30 before any
  answer was given, and corrected 17.
- Two agents per method answered 15 questions each, seeing only the question and that method's reader.
- Another agent graded both answers to each question without knowing which method wrote them.
- Tokens are characters divided by 4. Search was not tuned on these questions, and they are not in `search_eval.json`.

Limits: 30 questions, one run, AI writers and graders. The questions were written from the topics, which makes
them easier than real ones. Small differences between the methods may be chance.

## Not measured: human comprehension

No person took part. To measure it, pick about 6 questions from [questions.json](questions.json) without looking
at `facts`. Answer half from the topic pages and half from `kb.py search` and `read`, note the time for each, then
compare with `facts`.

## Files

- [questions.json](questions.json): questions, accepted topics, answer facts, wrong claims, evidence.
- [results.json](results.json): every answer with its citations, grade and characters read.
- [measure.py](measure.py): repeats the search comparison; results change as topics change.
