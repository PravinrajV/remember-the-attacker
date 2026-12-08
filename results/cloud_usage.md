# Meko Cloud Budget Guard (Dry Run Plan, lanes=parity)

- Dry run: `True`
- Stop line ratio: `70%`

| Meter | Baseline | This Run | Total | Stop Line (70%) | Free Quota | % Used |
|---|---:|---:|---:|---:|---:|---:|
| `memory_search` | 36 | 58 | 94 | 700 | 1000 | 9.4% |
| `kb_search` | 0 | 13 | 13 | 700 | 1000 | 1.3% |
| `context_search` | 0 | 6 | 6 | 700 | 1000 | 0.6% |
| `memory_add` | 20 | 50 | 70 | 7000 | 10000 | 0.7% |
| `conversation_turn` | 0 | 20 | 20 | 700 | 1000 | 2.0% |
| `datapack_create` | 2 | 2 | 4 | 7 | 10 | 40.0% |

- Unmetered session calls projected/recorded: `conversation_create`=11, `knowledgebase_upload_document`=0
