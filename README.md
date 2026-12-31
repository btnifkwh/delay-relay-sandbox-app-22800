# delay-relay-sandbox-app

Package version 3.0.0. A Harbor style B6 feature-implementation
task in the message middleware domain. The starter channel
delivers immediately only; the solver adds delayed delivery,
visibility timeout redelivery, exponential backoff with
deterministic jitter, dead-letter routing with reason codes,
per-topic quota fairness, persistence with restart recovery,
and effective cancellation. The full contract is in
`instruction.md`.

## Offline container path

```sh
docker compose build --no-cache
docker compose run --rm solve
docker compose run --rm verify
docker compose down -v --remove-orphans
```

The image is pinned to `python:3.12.7-slim-bookworm` and
installs the locked drivers in `requirements.lock` (pg8000
1.31.2 and redis 5.2.1 with their pinned transitive set). The
compose stack runs Postgres 16.4 and Redis 7.2 on an internal
bridge network, an API service whose `/health` endpoint probes
both stores and the channel, a solve service running the
deterministic live workload, and a verify service that judges
the current workspace tree: an untouched baseline exits
nonzero and a repaired tree exits zero. The solve service
mounts only the starter workspace, the environment, the
instruction, and the lock file.

## Local path

```sh
sh audit/verify_all.sh
sha256sum -c audit/SHA256SUMS
```

Python 3.12 and a POSIX shell run the offline verification:
baseline failure, both independent solutions passing every
test and scoring 100 on the rubric, negative controls
rejected, compliance and manifest checks green. Live
integration tests join in when `REQUIRE_LIVE_INFRA=1` with
Postgres, Redis, and the API reachable.

## Layout

- `task.yaml` and `instruction.md`: task metadata and contract.
- `starter/app/`: the channel package, the only editable area,
  standard library only, with real validation, clock, topic,
  metrics, audit, reporting, and health subsystems around the
  unfinished delivery core.
- `service/relay_service/`: fixed service layer mirroring
  channel operations into Postgres and caching statistics in
  Redis, with the HTTP API and the live workload.
- `environment/`: deterministic simulator, 2400 message
  fixture, virtual clock plan, and the Postgres schema.
- `solution/`: reference patch, alternative patch, patch
  applier, and `solve.sh`.
- `rubric.yaml` and `blocking_criteria.yaml`: 16 checks over
  code quality, test quality, change scope, and code
  standards, each with an executable `command` target, plus
  hard rules that force the total to zero.
- `grader/`: executable rubric engine and grade script.
- `tests/`: behavior, negative, infrastructure, and live
  integration suites.
- `milestones/` and `checkpoints/`: milestone DAG and the
  per milestone verification scripts.
- `audit/`: verification entrypoints, compliance scan,
  measured reports, and the SHA256 manifest.
- `spdx_inventory.json`: SPDX 2.3 inventory of every shipped
  component and pinned dependency.
