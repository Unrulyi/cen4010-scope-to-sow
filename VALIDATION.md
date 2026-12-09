# Validation Evidence

Recorded on 12/09/2026 on macOS (Apple Silicon) with Python 3.13.1 and Ollama 0.24.0 (`llama3.2:latest`). All test data is synthetic (`examples/synthetic_ah3e_notes.txt`).

## 1. Automated Unit Test Suite

Command:

```bash
python3 -m unittest discover -s tests -v
```

Result: **14/14 tests passed** in 0.077s.

- Baseline suite before final corrections: 13/13 passed in 0.039s.
- Post-correction suite: 14/14 passed (added regression coverage for the 90s Ollama timeout, `options.temperature = 0`, preserved 20s hosted timeout, and `list_items` returning AI evidence alongside rule-based items without duplicates).

## 2. Historical Defect Observed Before Final Corrections

During initial live Ollama testing against `examples/synthetic_ah3e_notes.txt`:

- **Cold-start timeout:** `analyze-ai` failed after ~20s with `Error: Model connection or response failed; original notes were preserved` (`TimeoutError`). Direct timing measured cold startup + response at **54.43s**, exceeding the original hardcoded 20s timeout. Notes remained intact (`notes_count: 1`, 0 partial items).
- **Warm-model run (before `temperature: 0`):** Succeeded in **10.65s**, extracting 3 of 5 lines (missed the dependency on a client-owned calendar account and the internal summary deliverable) and producing short evidence fragments (`Create a web form`, `out of scope`, `booking inquiries`).
- **Missing evidence in CLI `list`:** `list` did not display `ai_evidence.quote`, requiring a direct SQLite query to inspect evidence.

## 3. Final Live End-to-End Validation (After Corrections)

Commands executed against a fresh SQLite database (`demo_final_validation.sqlite3`, removed after validation):

1. `python3 scope_assistant.py create "Synthetic AH3E-style Final Validation"` -> `Project ID: 1`
2. `python3 scope_assistant.py note 1 examples/synthetic_ah3e_notes.txt` -> `Note ID: 1`
3. `python3 scope_assistant.py analyze-ai 1 --provider ollama --model llama3.2:latest`
   - Model was cold (unloaded prior to run).
   - Completed in **23.52s** (exit code `0`, would have failed under the prior 20s timeout).
   - Output: `AI candidate IDs: [1, 2, 3, 4]`
4. `python3 scope_assistant.py list 1`

```text
{'id': 1, 'kind': 'deliverable', 'status': 'PENDING', 'note_id': 1, 'body': 'web form for DJ and sound and lighting booking inquiries', 'evidence': 'Create a web form'}
{'id': 2, 'kind': 'exclusion', 'status': 'PENDING', 'note_id': 1, 'body': 'online payment checkout', 'evidence': 'An online payment checkout is out of scope'}
{'id': 3, 'kind': 'dependency', 'status': 'PENDING', 'note_id': 1, 'body': 'client-owned calendar account before calendar integration starts', 'evidence': 'The business requires a client-owned calendar account'}
{'id': 4, 'kind': 'question', 'status': 'PENDING', 'note_id': 1, 'body': 'Which calendar provider should receive booking inquiries?', 'evidence': 'Which calendar provider should receive booking inquiries?'}
```

5. Approval and export gate checks:
   - `export 1` before approval -> exit code `2`: `Error: Only approved projects can be exported`
   - `approve 1` while items are `PENDING` -> exit code `2`: `Error: Every scope item needs a review decision`
   - After accepting items 1, 2, 3, and 4 (`question`), `approve 1` -> exit code `2`: `Error: Resolve accepted open questions before approval`
   - After changing item 4 to `REJECTED`, `approve 1` -> `Approved`
6. `python3 scope_assistant.py export 1`

```markdown
# Scope summary: Synthetic AH3E-style Final Validation
Founder-approved draft for manual SOW writing. Not a contract.

## Included work
- web form for DJ and sound and lighting booking inquiries (source: note 1)

## Excluded work
- online payment checkout (source: note 1)

## Dependencies
- client-owned calendar account before calendar integration starts (source: note 1)

## Open questions
- None recorded
```

## 4. Observed AI Limitation

The synthetic input file contains 5 lines. The final `temperature: 0` run extracted 4 supported items across all four categories (`deliverable`, `exclusion`, `dependency`, `question`) and missed 1 line:

> Create an internal summary that separates booking intake from setup tasks.

This confirms that local AI extraction can still omit valid requirements and that mandatory human review remains essential before finalizing any SOW draft.
