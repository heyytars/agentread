# agentread for Hermes

Stops your agent from printing secret files, and keeps big searches from flooding its context.

It runs before every terminal command. It only reads the command text, so it adds no delay you can feel.

| Command the agent tries | What happens |
|---|---|
| Printing a secret file with `cat`, `grep`, `sed`, `head` and friends (env files, `*.pem`, `id_rsa`, token files) | **Blocked.** The agent is told to run `agentread keys FILE`, which lists key names and `set` or `empty`, never values. |
| Counting or listing matches (`grep -c`, `grep -l`) in a secret file | Allowed. Counts and file names show no values. |
| `grep -rn TODO ~/notes` (only in folders you list) | **Blocked** with the equivalent `agentread grep` line to copy. |
| Everything else | Untouched. |

## Install

```sh
hermes plugins install agentread
pipx install agentread      # puts the `agentread` command on your PATH; the block messages tell the agent to run it
```

The plugin installs the `agentread` Python package (`>=0.2.0,<0.3`) into Hermes. The command-line tool is separate, so the agent can run what the messages suggest.

## Settings (all optional, environment variables)

| Variable | Effect |
|---|---|
| `AGENTREAD_GUARD_DIRS` | Folders (separated like `PATH`) where broad raw searches are blocked. Empty means off. |
| `AGENTREAD_GUARD_EXEMPT` | Folders inside those that are never blocked, such as real code repos. |
| `AGENTREAD_GUARD_LOG` | A file path. If set, one JSON line per decision is appended (command cut to 400 characters, secrets redacted). Off by default. |
| `AGENTREAD_BYPASS=1` | Put it in front of one command to skip the broad-search rule. It never unlocks secret files. |

## What it does and doesn't do (disclosure)

- It inspects each terminal command string and the working directory. It does **not** run commands, spawn processes, open files to read their contents, or make network calls.
- It checks whether paths in a command are folders or files, to classify the command.
- It writes a log file only when `AGENTREAD_GUARD_LOG` is set. No telemetry.
- It does not touch Hermes approvals. It can only block a command, never approve one.
- It fails open: if the guard itself errors, the command runs.
- It is a seatbelt, not a sandbox. It judges the first real stage of a command, so a determined or obfuscated command can get past it. It does not cover tools other than `terminal`, such as `execute_code` or a file-reading tool.

MIT licensed. Source and tests: https://github.com/heyytars/agentread
