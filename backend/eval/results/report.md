# CircularLens evaluation report

- Date: 2026-12-21 11:38 UTC (commit `b3906ab`)
- Model provider: `fake`; embeddings `fake-hash-embedding`; answers `fake-extractive-answer`
- Retrieval: 30 candidates per search, 8 passages sent to the model
- Questions: 42 (37 with an expected source, 5 without); errors: 0

> This run used the offline stand-in models (`LLM_PROVIDER=fake`): word-hash embeddings and an extractive answerer with no language understanding. It measures the pipeline and the keyword half of retrieval, and is a floor, not the system's real quality. Run with `LLM_PROVIDER=gemini` for real numbers.

## Summary

| Metric | Result | Meaning |
| --- | --- | --- |
| Retrieval hit rate | 89% | an expected page is among the passages sent to the model |
| Citation accuracy | 73% | the answer cites an expected document and page (unanswered counts as a miss) |
| Citation precision | 84% | share of all citations given that point at an expected page |
| Key-fact accuracy | 43% | the answer contains the expected figure or phrase |
| "Not found" correctness | 60% | questions with no answer in the documents were answered "not found" |
| False "not found" rate | 14% | answerable questions wrongly answered "not found" |

Mean time per question: 0.02 s. Tokens used by questions: 92,701.

## By category

| Category | Questions | Retrieval hit | Citation accuracy | Key facts | Not-found correct |
| --- | --- | --- | --- | --- | --- |
| answerable (English question, English source) | 32 | 94% | 84% | 50% | n/a |
| cross_lingual (Bangla question, English source) | 3 | 33% | 0% | 0% | n/a |
| legacy_font (Bangla question, source in a legacy Bijoy-font PDF (known limitation)) | 2 | 100% | 0% | 0% | n/a |
| not_found (answer is in no document) | 5 | n/a | n/a | n/a | 60% |

## Documents

| File | Status | Pages | Chunks |
| --- | --- | --- | --- |
| bb-fe-circular-04-2025.pdf | ready | 1 | 3 |
| bb-fe-circular-17-2025.pdf | ready | 1 | 2 |
| bb-fe-circular-27-2025.pdf | ready | 2 | 5 |
| bb-fe-circular-34-2025.pdf | ready | 27 | 83 |
| bb-fe-circular-37-2025.pdf | ready | 122 | 313 |
| nbr-income-tax-at-a-glance.pdf | ready | 33 | 74 |
| bb-fepd1-circular-17-2026-bn.pdf | ready | 3 | 9 |
| bb-brpd-circular-02-2025-bn.pdf | ready | 2 | 6 |

## Questions

| ID | Category | Outcome | Retrieved | Cited | Key fact |
| --- | --- | --- | --- | --- | --- |
| fe04-arq-share | answerable | answered | yes | yes | no |
| fe04-arq-who | answerable | answered | yes | yes | no |
| fe04-arq-membership | answerable | answered | no | no | no |
| health-limit | answerable | answered | yes | yes | no |
| fe17-previous-limit | answerable | answered | yes | yes | yes |
| fe17-cash-notes | answerable | answered | yes | yes | yes |
| fe17-payee | answerable | answered | no | no | no |
| fe27-loan-type | answerable | answered | yes | yes | no |
| fe27-fees | answerable | answered | yes | yes | yes |
| fe27-nrb-reporting | answerable | answered | yes | yes | yes |
| fe27-ib-accounts | answerable | answered | yes | yes | yes |
| fe27-non-nrb | answerable | answered | yes | yes | yes |
| fe34-validity | answerable | answered | yes | yes | no |
| fe34-overdraft-period | answerable | answered | yes | yes | yes |
| fe34-nrb-home-loan | answerable | answered | yes | yes | yes |
| fe34-appendix2-date | answerable | answered | yes | yes | yes |
| fe34-type-a | answerable | answered | yes | no | no |
| fe34-type-c | answerable | answered | yes | no | no |
| fe34-type-b-taka-loan | answerable | answered | yes | yes | yes |
| fe34-quarterly-report | answerable | answered | yes | yes | yes |
| fe37-travel-quota | answerable | answered | yes | no | no |
| fe37-taka-cash | answerable | answered | yes | yes | yes |
| fe37-foreign-nationals | answerable | answered | yes | yes | yes |
| fe37-retain-in-hand | answerable | answered | yes | yes | no |
| fe37-school-study | answerable | answered | yes | yes | yes |
| nbr-threshold | answerable | answered | yes | yes | no |
| nbr-war-wounded | answerable | answered | yes | yes | no |
| nbr-minimum-tax-dhaka | answerable | answered | yes | yes | no |
| nbr-minimum-tax-other-city | answerable | answered | yes | yes | no |
| nbr-ipo-rebate | answerable | answered | yes | yes | yes |
| nbr-daily-penalty | answerable | answered | yes | yes | no |
| nbr-fake-tin | answerable | answered | yes | yes | yes |
| bn-health-limit | cross_lingual | not_found | yes | no | no |
| bn-minimum-tax | cross_lingual | not_found | no | no | no |
| bn-arq-share | cross_lingual | not_found | no | no | no |
| bn-rice-incentive | legacy_font | not_found | yes | no | no |
| bn-potato-incentive | legacy_font | not_found | yes | no | no |
| none-policy-rate | not_found | wrong (answered) | - | - | - |
| none-annual-leave | not_found | correct | - | - | - |
| none-exchange-rate | not_found | wrong (answered) | - | - | - |
| none-capital | not_found | correct | - | - | - |
| none-bn-policy-rate | not_found | correct | - | - | - |
