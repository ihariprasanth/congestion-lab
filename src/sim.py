"""Reproducible bottleneck simulation comparing Reno/CUBIC-like CC and DropTail/RED/CoDel AQM.

References:
- Allman, Paxson, Blanton (2009), RFC 5681: TCP Congestion Control.
- Rhee, Xu, Ha, Zimmermann, Eggert, Scheffenegger (2018), RFC 8312: CUBIC for Fast Long-Distance Networks.
- Floyd & Jacobson (1993), IEEE/ACM ToN: Random Early Detection Gateways for Congestion Avoidance.
- Nichols & Jacobson (2012), ACM Queue: Controlling Queue Delay (CoDel).
"""

from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List


@dataclass
class FlowState:
    flow_id: int
    rtt_ms: float
    cwnd: float = 4.0
    ssthresh: float = 32.0
    w_max: float = 4.0
    time_since_loss_ms: float = 0.0
    delivered_pkts: int = 0
    dropped_pkts: int = 0


@dataclass
class SimResult:
    cc: str
    aqm: str
    rtt_scenario: str
    seed: int
    link_util: float
    jains_fairness: float
    avg_queue_ms: float
    p95_queue_ms: float
    drop_rate: float


def jains_index(values: List[float]) -> float:
    if not values:
        return 0.0
    s = sum(values)
    sq = sum(v * v for v in values)
    if sq == 0.0:
        return 0.0
    return (s * s) / (len(values) * sq)


def run_simulation(
    cc: str = "reno",
    aqm: str = "droptail",
    rtt_ms_list: List[float] = (40.0, 40.0, 40.0),
    duration_ms: int = 20_000,
    tick_ms: float = 10.0,
    link_pkts_per_ms: float = 1.0,  # ~12 Mbps for 1500B packets
    buffer_pkts: int = 100,
    seed: int = 42,
) -> SimResult:
    """Discrete-time fluid-packet bottleneck queue simulator (fixed seed)."""
    rng = random.Random(seed)
    flows = [FlowState(flow_id=i, rtt_ms=r) for i, r in enumerate(rtt_ms_list)]

    queue: List[float] = []  # enqueue timestamps (ms)
    queue_delays: List[float] = []
    avg_q = 0.0
    red_min, red_max, red_pmax, red_wq = 20.0, 70.0, 0.12, 0.02
    codel_target, codel_interval = 5.0, 100.0
    codel_above_since: float | None = None
    codel_drop_count = 0
    codel_next_drop = 0.0

    total_offered = 0
    total_dropped = 0
    total_delivered = 0
    service_budget = 0.0
    t = 0.0

    steps = int(duration_ms / tick_ms)
    for _ in range(steps):
        t += tick_ms
        # 1. Each flow injects packets proportional to cwnd / (rtt + queue_delay)
        est_q_ms = (len(queue) / link_pkts_per_ms) if link_pkts_per_ms > 0 else 0.0
        for f in flows:
            f.time_since_loss_ms += tick_ms
            eff_rtt = max(1.0, f.rtt_ms + est_q_ms)
            send_rate = f.cwnd / eff_rtt
            pkts = int(send_rate * tick_ms + rng.random())
            for _p in range(pkts):
                total_offered += 1
                avg_q = (1.0 - red_wq) * avg_q + red_wq * len(queue)
                drop = False
                if len(queue) >= buffer_pkts:
                    drop = True
                elif aqm == "red":
                    if avg_q >= red_max:
                        drop = True
                    elif avg_q > red_min:
                        p = red_pmax * (avg_q - red_min) / (red_max - red_min)
                        if rng.random() < p:
                            drop = True

                if drop:
                    total_dropped += 1
                    f.dropped_pkts += 1
                    if cc == "reno":
                        f.ssthresh = max(2.0, f.cwnd * 0.5)
                        f.cwnd = f.ssthresh
                    elif cc == "cubic":
                        f.w_max = max(2.0, f.cwnd)
                        f.cwnd = max(2.0, f.cwnd * 0.7)
                        f.ssthresh = f.cwnd
                        f.time_since_loss_ms = 0.0
                else:
                    queue.append(t)
                    # Record delivery credit to flow proportional to accepted packets
                    f.delivered_pkts += 1
                    if cc == "reno":
                        if f.cwnd < f.ssthresh:
                            f.cwnd += 0.5
                        else:
                            f.cwnd += 1.0 / max(1.0, f.cwnd)
                    elif cc == "cubic":
                        c = 0.4
                        beta = 0.7
                        k = math.copysign(abs(f.w_max * (1.0 - beta) / c) ** (1.0 / 3.0), f.w_max * (1.0 - beta))
                        t_sec = f.time_since_loss_ms / 1000.0
                        w_cubic = c * ((t_sec - k) ** 3) + f.w_max
                        f.cwnd = max(f.cwnd + (1.0 / max(1.0, f.cwnd)), min(buffer_pkts * 1.5, w_cubic * 0.02 + f.cwnd * 0.98))

        # 2. Drain bottleneck link
        service_budget += link_pkts_per_ms * tick_ms
        while service_budget >= 1.0 and queue:
            enq_t = queue.pop(0)
            sojourn = t - enq_t
            if aqm == "codel":
                if sojourn > codel_target:
                    if codel_above_since is None:
                        codel_above_since = t
                    elif t - codel_above_since >= codel_interval and t >= codel_next_drop:
                        total_dropped += 1
                        codel_drop_count += 1
                        codel_next_drop = t + codel_interval / math.sqrt(codel_drop_count)
                        # Notify highest-cwnd flow (approximation of dominant flow drop)
                        victim = max(flows, key=lambda fl: fl.cwnd)
                        victim.dropped_pkts += 1
                        if cc == "reno":
                            victim.cwnd = max(2.0, victim.cwnd * 0.5)
                        else:
                            victim.w_max = max(2.0, victim.cwnd)
                            victim.cwnd = max(2.0, victim.cwnd * 0.7)
                            victim.time_since_loss_ms = 0.0
                        continue
                else:
                    codel_above_since = None
                    codel_drop_count = 0
            queue_delays.append(sojourn)
            total_delivered += 1
            service_budget -= 1.0

    capacity_pkts = link_pkts_per_ms * duration_ms
    link_util = min(1.0, total_delivered / max(1.0, capacity_pkts))
    sorted_q = sorted(queue_delays) if queue_delays else [0.0]
    avg_q_ms = sum(sorted_q) / len(sorted_q)
    p95_q_ms = sorted_q[int(0.95 * (len(sorted_q) - 1))]
    fair = jains_index([float(f.delivered_pkts) for f in flows])
    drop_rate = total_dropped / max(1, total_offered)

    scenario = "homogeneous_40ms" if len(set(rtt_ms_list)) == 1 else "heterogeneous_20_100ms"
    return SimResult(
        cc=cc,
        aqm=aqm,
        rtt_scenario=scenario,
        seed=seed,
        link_util=round(link_util, 4),
        jains_fairness=round(fair, 4),
        avg_queue_ms=round(avg_q_ms, 2),
        p95_queue_ms=round(p95_q_ms, 2),
        drop_rate=round(drop_rate, 4),
    )


def run_suite() -> List[SimResult]:
    results: List[SimResult] = []
    scenarios = [(40.0, 40.0, 40.0), (20.0, 60.0, 100.0)]
    for rtts in scenarios:
        for cc in ("reno", "cubic"):
            for aqm in ("droptail", "red", "codel"):
                results.append(run_simulation(cc=cc, aqm=aqm, rtt_ms_list=list(rtts), seed=42))
    return results


def main() -> None:
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = run_suite()
    csv_path = out_dir / "experiment_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()))
        writer.writeheader()
        for r in rows:
            writer.writerow(asdict(r))
    (out_dir / "experiment_results.json").write_text(json.dumps([asdict(r) for r in rows], indent=2) + "\n", encoding="utf-8")
    for r in rows:
        print(f"{r.rtt_scenario:22} {r.cc:5} {r.aqm:8} util={r.link_util:.3f} fair={r.jains_fairness:.3f} q_avg={r.avg_queue_ms:5.1f}ms q_p95={r.p95_queue_ms:5.1f}ms drop={r.drop_rate:.3f}")


if __name__ == "__main__":
    main()
