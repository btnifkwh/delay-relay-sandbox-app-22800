# License and provenance

## Originality

Every line of code, prose, and test in this package was written for
this task. The semantics are anchored in widely known message
middleware concepts (delayed delivery, ack-wait redelivery,
delivery limits with dead-letter routing, per-topic fairness), but
no upstream source code, documentation text, or fixture data was
copied from RabbitMQ, RocketMQ, NATS, or any other project.

## Synthetic data

`environment/seed_messages.json` is generated locally by
`environment/channel_sim.py` from fixed seed 22800: 3 topics, 800
synthetic messages each, delays spread over a 7200 second virtual
span. Payloads are synthetic labels. The package contains no real
production data, no personal data, and no access material of any
kind.

## Components

| Component | Version | License | Notes |
| --- | --- | --- | --- |
| Python | 3.12.7 (image python:3.12.7-slim-bookworm) | PSF-2.0 | Runtime, standard library only |
| This package | 1.0.0 | MIT | Original code, prose, tests, fixtures |

There are zero third party Python dependencies. Nothing is
installed at build time or run time, so the container build works
offline after the pinned base image pull. No component in the tree
carries a copyleft license; the SPDX inventory in
`audit/compliance_scan.txt` records the scan result.

## Grant

The original code, prose, tests, and synthetic fixtures in this
package are licensed under the MIT License in `LICENSE`. That grant
explicitly covers use for AI model training and evaluation, and
permits modification, rewriting, and derivative task variants, with
the copyright and permission notice retained.
