# One local Qwen model in seven roles

A local Qwen4-35B-A3B model built a Kanban board in Python, Tkinter, and SQLite. A separate Codex agent supervised the run. This kit lets you trace the handoffs and test the saved builds using a CPU. No model or API key is required.

[Download replay.zip](https://github.com/RainManVays/experiments/releases/download/qwen-kanban-v1/replay.zip) · [English intervention log (Excel)](https://github.com/RainManVays/experiments/releases/download/qwen-kanban-v1/interventions.en.xlsx) · [SHA-256 checksums](SHA256SUMS)

## Run the checks

Use Python 3.10 or later with Tkinter and SQLite. The commands below use Xvfb and xauth for headless Linux. On a graphical desktop, omit `xvfb-run -a`.

Extract the release asset `replay.zip` in a fresh directory. If you cloned this repository, start in `qwen-kanban/kanban-replay` and skip the first two commands.

```bash
unzip replay.zip
cd kanban-replay
xvfb-run -a python3 -I check.py
xvfb-run -a python3 -I team/replay.py
xvfb-run -a python3 -I c4/replay.py
xvfb-run -a python3 -I finish-rule/replay.py
```

The scripts run on temporary copies. They exercise known failures as well as fixes. An exit code of zero means the observed behavior matched the expected results.

| Script | What to look for |
| --- | --- |
| [check.py](kanban-replay/check.py) | The original board preserves order in 5 of 15 edits. Both fixed builds preserve it in all 15. |
| [team/replay.py](kanban-replay/team/replay.py) | Two QA scripts test the same build. The first drops the middle word from the expected text. The second passes. |
| [c4/replay.py](kanban-replay/c4/replay.py) | Checking widget order and checking screen coordinates give different verdicts on one working fix. |
| [finish-rule/replay.py](kanban-replay/finish-rule/replay.py) | Recompute four scores from ten saved runs and reproduce three writes to the wrong database in run 44B. |

To open the [finished board](kanban-replay/final/kanban.py) in a graphical session, run `python3 -I final/kanban.py demo.db` with a fresh database filename.

## Inspect the evidence

- [Original task](kanban-replay/TASK.md) and [role prompts](kanban-replay/prompts/) describe the work assigned to the local model.
- [Assignment log](kanban-replay/team/assignments.csv) records 61 assignments and 475 model calls. Look for feature `E2-F2` and compare interventions 6–8 with the [handoff record](kanban-replay/team/handoff.json).
- [Interventions](kanban-replay/interventions.csv) records the original instructions. The English spreadsheet summarizes each action and outcome using the same entry IDs.
- [Paired runs](kanban-replay/finish-rule/attempts.csv) and [turn history](kanban-replay/finish-rule/turns.csv) show when a patch passed, when the agent submitted, and when its tests touched the database.

The original UI, prompts, and logs are in Russian. The [original replay guide](kanban-replay/README.md) includes additional examples. The kit reproduces the checks on saved outputs. Generating new runs requires the full agent harness.
