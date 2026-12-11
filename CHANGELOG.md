# Changelog

## Unreleased
- Ranking: the file that defines a name comes first (one extra ripgrep pass; Python, JS/TS, Rust, Go, Java, Kotlin, Ruby shapes). Tests are demoted, docs only get their bonus when nothing defines the name.
- `scripts/bench_quality.py` and `scripts/quality_report.py`: a definition-lookup benchmark with a parser-built answer key, dev/test/holdout splits and optional rivals.

## 0.1.0

First public release.

- `grep`, `name`, `map`, `outline`, `read`, `recent`, `raw`, `keys`, `doctor`.
- Ranked, capped output (15 files, 8 KB) with next-step hints.
- Secret files never listed or printed; secret-shaped values redacted.
- DOCX and ODT search with the standard library, PDF through `pdftotext`.
- Guard core with a Claude Code hook and a Hermes plugin.
- `scripts/verify_recall.py`, `scripts/bench.py` and `scripts/leak_scan.py`.
