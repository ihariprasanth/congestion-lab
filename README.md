# congestion-lab v2.0

A reproducible `1 ms`-tick per-packet bottleneck queue simulator, multi-seed research benchmark (`225` runs), SVG chart generator, and **60fps interactive HTML5 Canvas network observatory** comparing:

- **Congestion Control:** `Reno` (RFC 5681), `CUBIC` (RFC 8312), `BBR-like` (model-based pacing)
- **Active Queue Management (AQM):** `DropTail`, `RED` (1993), `CoDel` (2012), `CoDel+ECN` (RFC 3168), `FQ-CoDel` (RFC 8290)
- **Workloads:** `homogeneous_40ms`, `heterogeneous_20_100ms`, `elephant_mice`

**Interactive Live Network Observatory:** https://ihariprasanth.github.io/congestion-lab/

## Research Question

How do modern AQMs (`CoDel`, `CoDel+ECN`, `FQ-CoDel`) and model-based pacing (`BBR-like`) compare against `DropTail`/`RED` and `Reno`/`CUBIC` across queueing delay, p99 tail latency, packet drops vs. ECN marks, link power, and Jain's fairness under equal, 5× disparate, and bursty elephant+mice workloads?

## References

1. M. Allman, V. Paxson, and E. Blanton, *TCP Congestion Control*, **RFC 5681**, 2009.
2. I. Rhee et al., *CUBIC for Fast Long-Distance Networks*, **RFC 8312**, 2018.
3. N. Cardwell, Y. Cheng, C. S. Gunn, S. H. Yeganeh, and V. Jacobson, *BBR: Congestion-Based Congestion Control*, **ACM Queue**, 2016.
4. S. Floyd and V. Jacobson, *Random Early Detection Gateways for Congestion Avoidance*, **IEEE/ACM ToN**, 1993.
5. K. Nichols and V. Jacobson, *Controlling Queue Delay (CoDel)*, **ACM Queue**, 2012.
6. K. Ramakrishnan, S. Floyd, and D. Black, *The Addition of Explicit Congestion Notification (ECN) to IP*, **RFC 3168**, 2001.
7. T. Hoeiland-Joergensen et al., *The Flow Queue CoDel Packet Scheduler and Active Queue Management Algorithm*, **RFC 8290**, 2018.

## Architecture

```mermaid
flowchart LR
    F["3 Flows (Reno / CUBIC / BBR)<br/>Homogeneous · 20/60/100ms · Elephant+Mice"] --> Q["Per-Packet Queue (1 ms tick)<br/>DropTail / RED / CoDel / CoDel+ECN / FQ-CoDel"]
    Q --> Drain["Link Drain (1 pkt/ms · 12s × 5 seeds)<br/>Actual Packet Owner Notification"]
    Drain --> CSV["results/summary_results.csv<br/>225 runs -> 5 SVG charts + Canvas UI"]
```

## Key Experimental Charts (225 Runs, 5 Seeds Each)

![Delay vs Fairness Pareto Frontier](docs/charts/delay_vs_fairness.svg)

![FQ-CoDel RTT Fairness](docs/charts/heterogeneous_fairness.svg)

![Bufferbloat Time-Series](docs/charts/bufferbloat_timeseries.svg)

![Packet Drops vs ECN Marking](docs/charts/drops_and_ecn.svg)

![Kleinrock Power Heatmap](docs/charts/power_heatmap.svg)

### Measured Summary — `heterogeneous_20_100ms` (`5` seeds mean, `util = 1.000`)

| CC | AQM | Jain's Fairness (±95% CI) | Avg Delay (ms) | p99 Delay (ms) | Drop Rate | ECN Rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| reno | droptail | `0.559 ± 0.000` | `83.7` | `99.0` | `0.24%` | `0.00%` |
| reno | red | `0.745 ± 0.059` | `18.3` | `31.6` | `0.41%` | `0.00%` |
| reno | codel | `0.718 ± 0.000` | `7.8` | `18.0` | `0.62%` | `0.00%` |
| reno | codel_ecn | `0.746 ± 0.000` | `9.3` | `24.0` | **`0.00%`** | `1.03%` |
| **reno** | **fq_codel** | **`0.975 ± 0.000`** | **`5.3`** | `25.0` | `0.81%` | `0.00%` |
| cubic | droptail | `0.518 ± 0.000` | `80.8` | `99.0` | `0.37%` | `0.00%` |
| cubic | red | `0.804 ± 0.063` | `20.0` | `32.2` | `0.62%` | `0.00%` |
| cubic | codel | `0.781 ± 0.000` | `8.5` | `14.0` | `0.98%` | `0.00%` |
| cubic | codel_ecn | `0.757 ± 0.000` | `9.9` | `16.0` | **`0.00%`** | `1.44%` |
| **cubic** | **fq_codel** | **`0.981 ± 0.000`** | **`6.8`** | `26.0` | `1.25%` | `0.00%` |
| bbr | droptail | `0.772 ± 0.000` | `42.9` | `99.0` | `14.03%` | `0.00%` |
| bbr | red | **`1.000 ± 0.001`** | `19.2` | `74.8` | `8.66%` | `0.00%` |
| bbr | codel | `0.929 ± 0.000` | `22.4` | `98.0` | `10.22%` | `0.00%` |
| bbr | codel_ecn | `0.765 ± 0.000` | `43.0` | `99.0` | `14.59%` | `4.47%` |
| bbr | fq_codel | `0.986 ± 0.000` | `24.6` | `153.0` | `10.88%` | `0.00%` |

## Key Findings (Including Honest Negative Results)

1. **FQ-CoDel solves both bufferbloat and RTT unfairness:** On 5× disparate RTTs (`20/60/100 ms`), `fq_codel` lifted fairness from `0.559 → 0.975` (`reno`) and `0.518 → 0.981` (`cubic`) while cutting average delay by **91.6–93.7%** (`83.7 → 5.3 ms` for Reno, `80.8 → 6.8 ms` for CUBIC).
2. **CoDel+ECN eliminates packet drops completely:** Under both `reno` and `cubic`, `codel_ecn` achieved **`0.00%` packet drop rate** while holding average queue delay below `10 ms` (`9.3–9.9 ms`) via RFC 3168 explicit marking (`1.03–1.44%`).
3. **Elephant+Mice protection:** On `elephant_mice`, `cubic + fq_codel` cut average queue delay by **85.6%** (`45.41 → 6.56 ms`) with `fairness = 1.000`.
4. **Negative finding — BBRv1-style probe aggression & loss:** Our simplified BBR model cycles `pacing_gain=1.25` and ignores ECN marks, causing **`8.66–14.59%` drop rates** and **`19.2–43.0 ms` average queue delay** (plus `153.0 ms` p99 spikes under `fq_codel`), mirroring the real-world **BBRv1 high-loss controversy** that motivated **BBRv2/v3**.
5. **Negative finding — single-queue AQM cannot fix RTT unfairness:** Even with `1 ms` ticks and exact packet-owner notification, single-queue `red`, `codel`, and `codel_ecn` stayed stuck at `0.718–0.804` fairness under `20/60/100 ms` RTTs.

## Limitations

- Discrete-time (`1 ms` tick) simulator without full Linux/ns-3 TCP SACK, RTO timers, delayed ACKs, or dynamic ACK compression.
- `bbr` is a simplified BtlBw/RTprop pacing model rather than full RFC-draft BBRv2/v3 loss/ECN response.
- In deterministic workloads, most policies converge to identical metrics across seeds (`ci95 = 0.000`); only randomized `RED` exhibits non-zero seed variance.

## Reproduce

```bash
python -m unittest discover -s tests -v
python src/sim.py --seeds 5 --duration-ms 12000
python scripts/generate_charts.py
```

## Open to Contributors

[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/ihariprasanth/congestion-lab/pulls) [![Good First Issues](https://img.shields.io/github/issues/ihariprasanth/congestion-lab/good%20first%20issue)](https://github.com/ihariprasanth/congestion-lab/issues) [![Open Issues](https://img.shields.io/github/issues/ihariprasanth/congestion-lab)](https://github.com/ihariprasanth/congestion-lab/issues)

Collaborators and open-source contributors are welcome! Check [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, test commands, and open ideas — or [open a feature idea issue](https://github.com/ihariprasanth/congestion-lab/issues/new/choose) to claim a task or request collaborator access.

## License

MIT License — see [LICENSE](LICENSE).
