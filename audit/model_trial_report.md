# Isolated Blind Model Trial Report

## Protocol

This trial ran an independent external AI model (`gpt-6.3-astra` via OpenAI Codex CLI `--json`) inside a physically isolated clean-room workspace containing only the starter source tree and task environment. Hidden tests, solutions, checkpoints, and audit files were absent during every model turn and were never shown or applied to the trial workspace.

## Measured Results

| Step | Stage | Model | Input / Output Tokens (API Metered) | Wall Time | Outcome |
| ---: | :--- | :--- | :--- | ---: | :--- |
| 1 | blind_model_attempt_m1 | gpt-6.3-astra | 18646 / 58 | 6.513 s | edited 0 file(s) |
| 2 | blind_model_attempt_m2 | gpt-6.3-astra | 18306 / 785 | 20.261 s | edited 1 file(s) |
| 3 | blind_model_attempt_m3 | gpt-6.3-astra | 20274 / 156 | 6.584 s | edited 0 file(s) |
| 4 | blind_model_attempt_m4 | gpt-6.3-astra | 17576 / 5112 | 106.453 s | edited 4 file(s) |
| 5 | blind_model_live_grading | gpt-6.3-astra (cumulative clean-room diff) | 0 / 0 | 46.389 s | exit 1; Ran 51 tests in 22.732s | FAILED (failures=2) |

## Calibration Summary

- Total API-metered tokens consumed: `74802` input tokens, `6111` output tokens.
- Distinct files modified autonomously by the blind model: `4` (`starter/app/channel.py, starter/app/lifecycle.py, starter/app/scheduler.py, starter/app/store.py`).
- Complete unified diff preserved in `audit/model_trial_diff.patch` (`35128` bytes), verified clean with `git apply --check`.
- Final blind model live grading outcome: `exit 1` (`exit 1; Ran 51 tests in 22.732s | FAILED (failures=2)`).
