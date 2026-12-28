# Third-party components, sources and licenses

Everything in `wardknot-harbor` is original work authored for this delivery and licensed under the
Apache License, Version 2.0 (see `LICENSE` and `NOTICE`). No third-party source code is vendored
into the repository. The only external component is the pinned container base image and the
runtime libraries it ships.

## Runtime components

| component | version | source | license | digest / hash | how it is used |
|---|---|---|---|---|---|
| Docker Official Image `python` (`3.11-slim`) | 3.11-slim (Debian 12 bookworm-slim) | https://hub.docker.com/_/python | PSF-2.0 for CPython; Debian packages carry GPL-2.0, LGPL-2.1, BSD, MIT and other free licenses | `sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d` (repo digest, pinned in `environment/Dockerfile`) | base image for the Harbor environment |
| CPython | 3.11.18 (inside the pinned image) | https://www.python.org/ | PSF-2.0 | bundled in the pinned base image | interpreter and standard library only (`sqlite3`, `hashlib`, `hmac`, `unittest`) |
| SQLite | 3.40.1 inside the image (3.46.1 on the host used for evidence runs) | https://www.sqlite.org/ | Public Domain | compiled into the image's `sqlite3` module | embedded relational store for new/legacy data |

The image is referenced by digest and is not redistributed inside this repository. No Python
packages are installed at build or run time (`PIP_NO_INDEX=1`, standard library only).

## Tools used to produce evidence (not distributed)

| tool | version | license | role |
|---|---|---|---|
| Docker Desktop / Docker Engine | 29.10.1 | Apache-2.0 | build and run the pinned image for the 3 cold boots |
| Git | 2.54.0 | GPL-2.0 | apply `solution/reference.patch` in the local grader |
| Python (host) | 3.11.9 | PSF-2.0 | run grading, mutation, audit and packaging scripts |

## Bid-stack deviation (honest note)

The bid proposal described the WardKnot services as Node 18 / NestJS + MariaDB 10.11 to .NET 8 +
PostgreSQL 17 + NATS. The delivered Harbor task implements the same business invariants (chart
signatures and JSON segments, order/medication state machines, offline replay, optimistic
concurrency, atomic outbox, minimum-disclosure access, hash-chained audit, resumable migration and
reconciliation/cutover) in a self-contained Python 3.11 + SQLite reference environment. Node,
NestJS, MariaDB, .NET, PostgreSQL and NATS are **not** used or bundled; the legacy/new stores are
represented by `legacy.db` and `new.db` SQLite files with identical table/column contracts. This
keeps the environment offline, digest-pinned and reproducible within the delivery window. The
12 grading groups, 32 mutants, 8 milestone checkpoints, trial and 9-class audit promised in the bid
are all delivered and really executed.

## Synthetic data statement

`wardknot.migrate.seed_legacy` deterministically generates all clinical records from a seed.
Identifiers use obvious synthetic prefixes (`MRN-SYN-*`, `SYN-PAT-*`, `SYN-DRUG-*`, `ORD-SYN-*`,
`ADM-SYN-*`, `syn-*` actors). There is no real patient, protected health information, production
data, credential, phone number, e-mail address or other personal data anywhere in this repository.
Fields in `INJECTION_MARKER` are inert test strings used to prove that chart text is treated as
data, never as instructions.

## Third-party license texts

CPython (PSF-2.0): https://docs.python.org/3/license.html
Debian copyright: https://www.debian.org/legal/licenses/
Docker Official Image metadata: https://github.com/docker-library/python
