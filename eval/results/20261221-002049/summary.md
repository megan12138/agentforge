# Evaluation 20261221-002049

Model: `deepseek-flash`

| Task | Mode | Run | System says | Hidden check | LLM calls | Tokens | Time |
|---|---|---|---|---|---|---|---|
| task_01 | baseline | 1 | passed | pass | 6 | 20704 | 22.9 s |
| task_01 | baseline | 2 | passed | pass | 5 | 15498 | 14.5 s |
| task_02 | baseline | 1 | passed | pass | 8 | 29850 | 9.2 s |
| task_02 | baseline | 2 | passed | **fail** | 8 | 33354 | 12.6 s |
| task_03 | baseline | 1 | passed | pass | 6 | 24073 | 16.2 s |
| task_03 | baseline | 2 | passed | pass | 7 | 23034 | 13.3 s |

## Summary

- **baseline**: hidden check passed 5/6; system passed but hidden failed 1; avg tokens 24419; avg time 14.8 s

## Hidden check failures

- task_02 baseline run 2: #error not visible
