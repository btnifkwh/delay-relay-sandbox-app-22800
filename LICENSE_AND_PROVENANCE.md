# License and provenance

Package version 3.0.0.

## Originality

Every line of code, prose, and test in this package was written
for this task. The semantics are anchored in widely known
message middleware concepts (delayed delivery, ack-wait
redelivery, delivery limits with dead-letter routing, per-topic
fairness), but no upstream source code, documentation text, or
fixture data was copied from RabbitMQ, RocketMQ, NATS, or any
other project.

## Synthetic data

`environment/seed_messages.json` is generated locally by
`environment/channel_sim.py` from fixed seed 22800: 3 topics,
800 synthetic messages each, delays spread over a 7200 second
virtual span. Payloads are synthetic labels. The package
contains no real production data, no personal data, and no
access material of any kind.

## Components

| Component | Version | License | Notes |
| --- | --- | --- | --- |
| Python | 3.12.7 (image python:3.12.7-slim-bookworm) | PSF-2.0 | Runtime |
| pg8000 | 1.31.2 | BSD-3-Clause | Postgres driver, service layer |
| redis | 5.2.1 | MIT | Redis driver, service layer |
| asn1crypto | 1.5.1 | MIT | pg8000 transitive dependency |
| scramp | 1.4.5 | MIT | pg8000 transitive dependency |
| python-dateutil | 2.9.0.post0 | MIT | pg8000 transitive dependency |
| six | 1.16.0 | MIT | python-dateutil transitive dependency |
| Postgres | 16.4-alpine | PostgreSQL | Event ledger store |
| Redis server | 7.2-alpine | BSD-3-Clause | Statistics cache |
| This package | 3.0.0 | MIT | Original code, prose, tests, fixtures |

The starter package under `starter/app/` uses only the Python
standard library. The service layer uses the pinned drivers in
`requirements.lock`, installed at image build time. No
component in the tree carries a copyleft license. The full
SPDX 2.3 inventory lives in `spdx_inventory.json` at the
package root and covers every component in the table above.

## Grant

The original code, prose, tests, and synthetic fixtures in this
package are licensed under the MIT License in `LICENSE`. That
grant explicitly covers use for AI model training and
evaluation, and permits modification, rewriting, and derivative
task variants, with the copyright and permission notice
retained.
