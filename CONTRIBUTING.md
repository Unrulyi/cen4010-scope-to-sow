# Development and Contribution Guide

This repository contains the CEN 4010 Final Project prototype for the Scope-to-SOW Review Assistant.

## Local Development

- Python 3.10+ (tested on Python 3.13.1) using the Python standard library only.
- Ollama installed locally for live AI extraction (`llama3.2:latest`).

Run the automated test suite after any change:

```bash
python3 -m unittest discover -s tests -v
```

## Guidelines

- Keep all example and test data synthetic. Never commit real client notes, credentials, API keys, `.env` files, or local `.sqlite3` database files.
- Preserve human review and approval gates: AI-generated items must remain `PENDING` until explicitly reviewed and approved before export.
- Keep AI extraction strict: reject malformed JSON, invalid categories, and candidates without verbatim evidence from the source note, without silently falling back to rule-based parsing.
