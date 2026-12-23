# congestion-lab (Research Report)

**Research Question:** How do Active Queue Management policies (`DropTail` baseline, `RED`, and `CoDel`) interact with `Reno`-like and `CUBIC`-like congestion control on queueing delay, link utilization, drop rate, and Jain's fairness index under both homogeneous (`40ms`) and heterogeneous (`20/60/100ms`) RTT workloads?

## References

1. M. Allman, V. Paxson, and E. Blanton, *TCP Congestion Control*, **RFC 5681**, September 2009.
2. I. Rhee, L. Xu, S. Ha, A. Zimmermann, L. Eggert, and R. Scheffenegger, *CUBIC for Fast Long-Distance Networks*, **RFC 8312**, February 2018.
3. S. Floyd and V. Jacobson, *Random Early Detection Gateways for Congestion Avoidance*, **IEEE/ACM Transactions on Networking**, vol. 1, no. 4, pp. 397–413, August 1993.
4. K. Nichols and V. Jacobson, *Controlling Queue Delay* (CoDel), **ACM Queue**, July 2012.

## Architecture

```mermaid
flowchart LR
    F["3 Competing Flows<br/>Reno or CUBIC (cwnd/RTT)"] --> Q["Bottleneck Queue (100 pkts)<br/>DropTail / RED / CoDel"]
    Q --> Drain["Link Drain<br/>1 pkt/ms · 20s sim · seed=42"]
    Drain --> CSV["results/experiment_results.csv<br/>util · fairness · avg/p95 delay · drop"]
```

## Measured Experimental Results (`seed=42`, `duration=20s`, `buffer=100 pkts`)

| RTT Scenario | CC | AQM | Link Util | Jain's Fairness | Avg Queue (ms) | p95 Queue (ms) | Drop Rate |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `homogeneous_40ms` | reno | droptail | 1.000 | 0.582 | 81.2 | 90.0 | 0.005 |
| `homogeneous_40ms` | reno | red | 1.000 | 0.994 | 16.1 | 30.0 | 0.005 |
| `homogeneous_40ms` | reno | codel | 1.000 | 1.000 | 29.6 | 50.0 | 0.024 |
| `homogeneous_40ms` | cubic | droptail | 1.000 | 0.568 | 79.2 | 90.0 | 0.009 |
| `homogeneous_40ms` | cubic | red | 1.000 | 0.997 | 17.4 | 30.0 | 0.008 |
| `homogeneous_40ms` | cubic | codel | 1.000 | 1.000 | 11.7 | 20.0 | 0.009 |
| `heterogeneous_20_100ms` | reno | droptail | 1.000 | 0.474 | 76.3 | 90.0 | 0.004 |
| `heterogeneous_20_100ms` | reno | red | 1.000 | 0.796 | 14.8 | 30.0 | 0.004 |
| `heterogeneous_20_100ms` | reno | codel | 1.000 | 0.807 | 23.5 | 40.0 | 0.023 |
| `heterogeneous_20_100ms` | cubic | droptail | 1.000 | 0.429 | 78.1 | 90.0 | 0.007 |
| `heterogeneous_20_100ms` | cubic | red | 1.000 | 0.760 | 17.0 | 30.0 | 0.007 |
| `heterogeneous_20_100ms` | cubic | codel | 1.000 | 0.751 | 11.4 | 20.0 | 0.008 |

## Key Findings (Including Negative Results)

1. **Bufferbloat reduction**: Both `RED` and `CoDel` cut average queue delay by **63–85%** vs. `DropTail` while keeping link utilization at `1.000`.
2. **Negative finding — CoDel + Reno drop penalty**: With our simple dominant-flow drop notification, `reno + codel` incurred **4.8× higher drop rate** (`0.024` vs. `0.005`) and **higher average queue delay** (`29.6 ms` vs. `16.1 ms`) than `reno + red`, showing CoDel's aggressive `1/sqrt(count)` drop schedule can over-signal under coarse 10ms tick timing.
3. **Negative finding — Persistent RTT unfairness**: Under heterogeneous RTTs (`20/60/100ms`), Jain's fairness drops sharply for **all** policies (`0.429–0.807`), confirming that single-queue AQM alone cannot equalize throughput across disparate RTTs without per-flow fair queueing.

## Limitations

- Simplified discrete-time (`10ms` tick) simulator rather than full packet-level ns-3/Linux TCP stacks (no SACK, delayed ACKs, RTOs, or ECN marking).
- CoDel drops notify the highest-`cwnd` flow rather than the actual dequeued packet owner.
- Only one bottleneck topology and one seed (`seed=42`) reported in the summary table; multi-seed confidence intervals are left as future work.

## Reproduce

```bash
python -m unittest discover -s tests -v
python src/sim.py
```

## License

MIT License — see [LICENSE](LICENSE).
