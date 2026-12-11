# Contributing

Small, focused pull requests are easiest to review.

1. `pip install -e ".[test]"` and make sure `pytest` passes before you start.
2. Add a test with your change. Tests live in `tests/` and use synthetic fixtures only: never real documents, real paths or real credentials. Build fake secrets at runtime (for example `"gh" + "p_" + "A" * 36`) so secret scanners do not flag the repo.
3. Run `python scripts/leak_scan.py`. It must print `CLEAN`.
4. If you change search behavior, run `python scripts/verify_recall.py <public checkout>` and keep it at 100%.
5. If you change the guard, add a case to both lists in `tests/test_guard.py`: one that must stay blocked and one that must stay allowed.

The guard fails open on purpose. An internal error must never wedge an agent.
