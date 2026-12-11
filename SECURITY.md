# Security

If you find a way to make `agentread` print the contents of a secret file, skip the guard when it should not be skippable, or crash on a crafted document, please report it privately through GitHub's "Report a vulnerability" button on this repo, not as a public issue.

In scope: the secret-file rules, the redaction patterns, the Claude Code and Hermes guards, and document parsing (DOCX and ODT are parsed from untrusted files; DTDs and entity declarations are refused and size is capped).

Out of scope: anything that needs the agent to run arbitrary code, since the guard is a seatbelt and not a sandbox (see "Limits" in the README).
