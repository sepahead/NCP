# Claude Code guide for NCP

@AGENTS.md

[`AGENTS.md`](AGENTS.md), imported above, is the durable repository policy. It takes
precedence over this guide.

## Start here

1. Read `README.md` and the required specification and status documents for the change.
2. Read `DOCUMENTATION_STYLE.md` before you change maintained prose.
3. Inspect the owning source, generator, tests, formal models, and current evidence.
4. Preserve unrelated work in a dirty checkout.

## Reminders

- The owner authorizes unsigned commits, pushes, and merges to `main` after the
  applicable complete gates pass.
- Do not add AI attribution or co-author trailers to commits or pull requests.
- Keep `spec/`, `spec/ncp2-rules.json`, `rust/`, `python/`, `bindings/zenoh/`, `formal/`,
  generated vectors, and `conformance/requirements.json` synchronized in one change.
- Do not hand-edit generated vectors, diagrams, or the mutant table.
- Keep every unexecuted external gate recorded as **NOT RUN**.
- Model review is optional, read-only advice. It is not certification evidence.

Run [`scripts/check_ncp2.sh`](scripts/check_ncp2.sh),
[`scripts/check_ncp2_zenoh.sh`](scripts/check_ncp2_zenoh.sh), and
[`scripts/check_ncp2_advisories.sh`](scripts/check_ncp2_advisories.sh) as applicable before
pushing. Report the exact local results and each gate that remains **NOT RUN**.
