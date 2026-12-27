# Contributing to congestion-lab

Thank you for your interest in contributing! This project is **open to collaborators and contributors** — whether you want to fix a bug, add a benchmark or algorithm, sharpen documentation, or improve the interactive visualizer.

## How to Join

1. Browse open issues or pick an idea from the list below.
2. Comment on an issue (or open a new one with the **Feature or Research Idea** template) so we can coordinate and avoid duplicate work.
3. Fork the repository, create a focused branch (`feat/short-name` or `fix/short-name`), and open a Pull Request.

## Local Setup

```bash
python3 --version  # Python 3.10+ stdlib only (no pip dependencies required)
```

## Verify Before Opening a PR

```bash
python3 -m unittest discover -s tests -v
python3 src/sim.py --seeds 2 --duration-ms 6000 --out-dir /tmp/congestion_test
python3 scripts/generate_charts.py
```

## Open Ideas & Good First Issues

- Implement `BBRv2`-style loss/ECN response and compare drop rates against the current BBRv1-like model.
- Add `PIE` (RFC 8033) or `CAKE` AQM policies alongside DropTail, RED, CoDel, CoDel+ECN, and FQ-CoDel.
- Add multi-bottleneck dumbbell topologies or dynamic flow join/leave bursts.
- Add a live CSV trace download button inside the `docs/` Network Observatory UI.
- Compare Jain's fairness across varying buffer sizes (`20–200` packets) and export a new SVG chart.

## PR Guidelines

- Keep changes focused and small; one feature or fix per PR.
- Include deterministic tests and verify CI passes.
- Never fabricate metrics or benchmark results — include the exact command and environment used for any reported numbers.
- Do not commit secrets, API keys, `.env` files, or build artifacts.
- By contributing, you agree that your contributions will be licensed under the repository's MIT License.
