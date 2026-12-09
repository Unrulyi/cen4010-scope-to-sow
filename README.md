# Scope-to-SOW Review Assistant

CEN 4010: Principles of Software Engineering — Final Project  
**Student:** Michael Bryan | **Organization:** Fikiri Solutions LLC

## Project Overview

The Scope-to-SOW Review Assistant is a local, human-in-the-loop Python CLI prototype built for Fikiri Solutions LLC. It helps turn raw client discovery notes into structured scope candidates (deliverables, exclusions, dependencies, and open questions), links every AI-generated suggestion to a verbatim quote from the original note, enforces mandatory founder review and approval, and exports an approved draft summary for manual Statement of Work (SOW) writing.

The motivating client scenario is Aim High Hit Higher Enterprise (AH3E), an event-services business whose discovery discussions mix booking intake goals, out-of-scope requests, client prerequisites, and unanswered questions. All demonstration data in this repository is synthetic and contains no confidential client records.

## Business Problem

Early client discovery notes are typically informal and unstructured. A single meeting note can contain deliverables to build, items explicitly excluded from phase one, client-owned account dependencies, and unresolved questions. If these items are not separated, verified against source notes, and reviewed before drafting an SOW, scope misunderstandings and rework follow. Generic chat tools can summarize notes, but they can also invent requirements or omit source traceability. This prototype addresses that gap with strict verbatim evidence verification and a hard approval gate.

## How the Application Works

1. **Create a project** in the local SQLite database (`DRAFT` state).
2. **Import discovery notes** from a plain-text file (1 to 12,000 characters).
3. **Extract scope candidates** using either:
   - `analyze-ai`: local Ollama model (`llama3.2:latest`) with structured JSON output, `temperature: 0`, 90-second request timeout, strict schema validation, and verbatim substring evidence checks.
   - `analyze`: rule-based baseline organizer retained as a non-AI comparison.
4. **Inspect candidates and evidence** with `list`, which displays each item's ID, category, status, source note ID, body, and verbatim supporting quote.
5. **Review each candidate** (`ACCEPTED` or `REJECTED`) with every decision recorded in the `events` audit table.
6. **Approve the project** once all items are reviewed and no accepted open questions remain unresolved.
7. **Export the approved summary** as Markdown text citing each item's source note.

## Architecture

- **CLI and workflow layer (`scope_assistant.py`):** Argument parsing, project/note intake, rule-based baseline, AI workflow coordination, review/approval gates, audit logging, and approved-only export.
- **AI extraction adapter (`ai_extraction.py`):** Local Ollama `/api/chat` integration over loopback HTTP (`127.0.0.1` / `localhost` / `::1`) using Python's `urllib.request`, plus an optional opt-in HTTPS OpenAI-compatible adapter. Enforces JSON structure, allowed categories, item limits, and verbatim evidence substring checks before any database write.
- **Storage layer (SQLite):** Five relational tables with foreign keys and cascading delete (`projects`, `notes`, `items`, `events`, and `ai_evidence`). AI extraction writes candidates all-or-nothing inside a transaction; model errors never delete or corrupt saved notes.
- **Approval control:** Unapproved projects cannot be exported; pending items or accepted open questions block approval.

## Requirements

Mapped from CEN 4010 Assignments 1 and 2:

| Requirement | Status | Implementation / Notes |
|---|---|---|
| FR-01: Project and discovery note intake | Partial | `create`, `note` commands with length validation; full client metadata fields omitted from CLI slice. |
| FR-02: AI scope extraction with source checks | Implemented | `analyze-ai` with Ollama `llama3.2:latest`, strict JSON schema, and verbatim `ai_evidence` validation. |
| FR-03: Human review workflow | Implemented | `list` (with evidence) and `review` (`ACCEPTED` / `REJECTED`) before approval; simplified local `founder` identity. |
| FR-04: Budget/timeline conflict detection | Not implemented | Outside prototype scope. |
| FR-05: Approval gate and approved-only export | Implemented | `approve` blocks pending items and accepted open questions; `export` blocks unapproved projects. |
| FR-06: Source traceability and audit trail | Partial | `items.note_id`, `ai_evidence.quote`, and `events` table; full reporting UI out of scope. |
| NFR-01/03/04/05/07/08: Local privacy, traceability, approval gate, failure safety, labeled draft, cascading delete | Partial / Implemented | Local loopback default, explicit `--allow-remote` opt-in, all-or-nothing writes, draft disclaimer, `ON DELETE CASCADE`. |
| NFR-02/06: Production authentication and performance benchmarks | Not implemented | Single-user local prototype; no auth server or formal load testing. |

## Prerequisites

- **Python 3.10+** (verified on Python 3.13.1). No third-party Python packages are required.
- **Ollama** installed and running locally for AI extraction (verified with Ollama 0.24.0).
- Local model `llama3.2:latest` available in Ollama (`ollama pull llama3.2:latest`).

## Installation and Configuration

```bash
git clone https://github.com/Unrulyi/cen4010-scope-to-sow.git
cd cen4010-scope-to-sow
python3 --version
```

Start Ollama (if not already running) and verify `llama3.2:latest` is available:

```bash
ollama list
```

If `llama3.2:latest` is not listed:

```bash
ollama pull llama3.2:latest
```

The local SQLite database (`scope_demo.sqlite3`) is created automatically on first run and is ignored by `.gitignore`. You can also specify a custom database path with `--db path/to/file.sqlite3`.

## Running the Prototype

### AI-Enabled Workflow (Ollama)

```bash
python3 scope_assistant.py create "Synthetic AH3E-style booking example"
python3 scope_assistant.py note 1 examples/synthetic_ah3e_notes.txt
python3 scope_assistant.py analyze-ai 1 --provider ollama --model llama3.2:latest
python3 scope_assistant.py list 1
```

Inspect the listed item IDs and evidence quotes. Attempting `export 1` before approval or `approve 1` while items are `PENDING` is blocked. Review each listed item ID:

```bash
python3 scope_assistant.py review 1 ACCEPTED
python3 scope_assistant.py review 2 ACCEPTED
python3 scope_assistant.py review 3 ACCEPTED
python3 scope_assistant.py review 4 REJECTED
```

Then approve and export:

```bash
python3 scope_assistant.py approve 1
python3 scope_assistant.py export 1
```

### Rule-Based Baseline (No AI Required)

```bash
python3 scope_assistant.py create "Rule-based baseline example"
python3 scope_assistant.py note 2 examples/synthetic_ah3e_notes.txt
python3 scope_assistant.py analyze 2
python3 scope_assistant.py list 2
```

### Optional Hosted Provider

Hosted OpenAI-compatible `/chat/completions` mode fails closed unless `--allow-remote`, HTTPS, `SCOPE_HOSTED_MODEL`, and `SCOPE_HOSTED_API_KEY` are explicitly supplied. Only use synthetic or authorized data:

```bash
export SCOPE_HOSTED_URL="https://your-provider.example/v1"
export SCOPE_HOSTED_MODEL="your-model-name"
export SCOPE_HOSTED_API_KEY="your-secret-key"
python3 scope_assistant.py analyze-ai 1 --provider hosted --allow-remote
```

## Running the Tests

```bash
python3 -m unittest discover -s tests -v
```

Expected result: **14 tests pass** (covering provider URL/consent rules, Ollama 90s timeout and `temperature: 0` payload, hosted 20s timeout, hallucinated-evidence rejection, malformed JSON rejection, atomic failure handling, `list_items` evidence display without duplicates, review/approval gates, open-question blocking, non-founder denial, and cascading project deletion).

## Validation Evidence

See [VALIDATION.md](VALIDATION.md) for the full recorded test log and live Ollama run. Summary of verified results (12/09/2026):

- **Unit tests:** 14/14 passed in 0.077s.
- **Cold-start live Ollama run:** `analyze-ai 1 --provider ollama --model llama3.2:latest` completed in 23.52s with the 90s timeout (previously failed at 20s during a 54.43s cold start) and generated 4 supported candidates covering all four categories (`deliverable`, `exclusion`, `dependency`, `question`).
- **Evidence verification:** `list 1` displayed verbatim supporting quotes from note 1 alongside each AI item.
- **Approval controls:** Export before approval, approval with pending items, and approval with an accepted open question were all blocked with exit code 2.
- **Export:** After reviewing all items and resolving the open question, `approve 1` and `export 1` produced the labeled Markdown scope summary with note references.

## Limitations

- **Incomplete AI extraction:** In live testing on the 5-line synthetic note, `llama3.2:latest` extracted 4 supported items and missed 1 deliverable ("Create an internal summary that separates booking intake from setup tasks."). `temperature: 0` improves consistency but does not guarantee deterministic or complete extraction; human review remains required.
- **Local-only prototype:** Command-line interface only; no web frontend, cloud hosting, or multi-user sync.
- **Simplified reviewer identity:** CLI commands pass the literal reviewer `founder`. This is not production authentication. Do not deploy publicly or process confidential client data without adding real authentication.
- **Open question handling:** Rejecting a question removes it from the approved export; a production workflow would track deferred or escalated questions explicitly.
- **Excluded features:** Budget/timeline conflict checks (FR-04), formal performance testing, and automated SOW/contract generation are outside prototype scope.

## AI-Assisted Development

AI assistance was used during initial code scaffolding, Phase 2 adapter drafting, targeted bug-fix implementation, and documentation drafting. Every change was reviewed locally, verified against the 14-test unit suite, and validated end-to-end against a live local Ollama instance (`llama3.2:latest`). Observed failures (such as the initial 20-second cold-start timeout and missed fifth discovery line) are documented directly rather than hidden.

## Repository and Demonstration

- **GitHub Repository:** https://github.com/Unrulyi/cen4010-scope-to-sow
- **Local Demonstration:** Clone the repository, ensure Ollama is running with `llama3.2:latest`, run `python3 -m unittest discover -s tests -v`, and execute the commands in [Running the Prototype](#running-the-prototype).
