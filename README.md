# delay-relay-sandbox-app

A Harbor style B6 feature-implementation task in the message
middleware domain. The starter channel delivers immediately only;
the solver adds delayed delivery, visibility timeout redelivery,
exponential backoff with deterministic jitter, dead-letter routing
with reason codes, per-topic quota fairness, persistence with
restart recovery, and effective cancellation. The full contract is
in `instruction.md`.

## Offline container path

```sh
docker compose build --no-cache
docker compose run --rm verify
docker compose down -v --remove-orphans
```

The image is pinned to `python:3.12.7-slim-bookworm`, copies the
package, installs nothing, and defaults to `sh audit/verify_all.sh`.
Both compose services run with `network_mode: none`. The solve
service mounts only the starter workspace, the environment, the
solution directory, and the instruction; tests, grader, and audit
artifacts stay unmounted.

## Local path

```sh
sh audit/verify_all.sh
sha256sum -c audit/SHA256SUMS
```

Python 3.12 and a POSIX shell are enough. Runtime, tests, grader,
and verification are standard library only, so there are zero third
party dependencies.

## Layout

- `task.yaml` and `instruction.md`: task metadata and the contract.
- `environment/`: deterministic simulator, 2400 message fixture,
  and the virtual clock plan with two restarts.
- `starter/app/`: immediate-only channel, the only editable area.
- `solution/`: reference patch, alternative patch, patch applier,
  and `solve.sh`.
- `rubric.yaml` and `blocking_criteria.yaml`: 16 checks over code
  quality, test quality, change scope, and code standards, each
  with an executable `command` target (`--check <id>` on the rubric
  engine, exit 0 only when that check passes), plus hard rules that
  force the total to zero.
- `grader/`: executable rubric engine and grade script.
- `tests/`: behavior tests and negative cases, run with unittest.
- `audit/`: verification entrypoint, measured reports and logs,
  model trial evidence, provenance hashes, and the SHA256 manifest.

Verification proves the shipped baseline fails, both the reference
and the alternative implementation pass every test and score 100 on
the rubric, and four cheating controls are rejected.
