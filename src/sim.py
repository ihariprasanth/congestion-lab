"""Reproducible bottleneck queue simulator (v2.0):
  Congestion Control : Reno (RFC 5681), CUBIC (RFC 8312), BBR-like (Cardwell et al. 2016/2017)
  AQM Policies       : DropTail, RED (1993), CoDel (2012), CoDel+ECN (RFC 3168), FQ-CoDel (RFC 8290)
  RTT Scenarios      : homogeneous_40ms, heterogeneous_20_100ms, elephant_mice

Upgrades over v1.0:
  - Per-packet flow ownership (Packet dataclass) so AQMs notify the actual packet owner.
  - 1 ms discrete-time tick resolution (down from 10 ms) for accurate CoDel/BBR dynamics.
  - Multi-seed confidence intervals (mean +- 95% CI) across 45 configs x N seeds.
  - Exportable time-series traces (queue delay, per-flow cwnd, delivery rate) for charts & web UI.

References:
  - Allman, Paxson, Blanton (2009), RFC 5681: TCP Congestion Control.
  - Rhee, Xu, Ha, Zimmermann, Eggert, Scheffenegger (2018), RFC 8312: CUBIC.
  - Cardwell, Cheng, Gunn, Yeganeh, Jacobson (2016/2017), ACM Queue: BBR Congestion Control.
  - Floyd & Jacobson (1993), IEEE/ACM ToN: Random Early Detection (RED).
  - Nichols & Jacobson (2012), ACM Queue: Controlling Queue Delay (CoDel).
  - Ramakrishnan, Floyd, Black (2001), RFC 3168: Explicit Congestion Notification (ECN).
  - Hoeiland-Joergensen et al. (2018), RFC 8290: Flow Queue CoDel (FQ-CoDel).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Sequence, Tuple

CC_LIST = ("reno", "cubic", "bbr")
AQM_LIST = ("droptail", "red", "codel", "codel_ecn", "fq_codel")
SCENARIOS: Dict[str, Tuple[float, ...]] = {
    "homogeneous_40ms": (40.0, 40.0, 40.0),
    "heterogeneous_20_100ms": (20.0, 60.0, 100.0),
    "elephant_mice": (20.0, 60.0, 60.0),
}
BBR_PACING_CYCLE = (1.25, 0.75, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)


@dataclass
class Packet:
    flow_id: int
    enqueue_t: float
    ecn_marked: bool = False


@dataclass
class CoDelState:
    target_ms: float = 5.0
    interval_ms: float = 100.0
    above_since: Optional[float] = None
    drop_count: int = 0
    next_drop_t: float = 0.0

    def should_signal(self, sojourn_ms: float, now_ms: float) -> bool:
        if sojourn_ms > self.target_ms:
            if self.above_since is None:
                self.above_since = now_ms
                return False
            if now_ms - self.above_since >= self.interval_ms and now_ms >= self.next_drop_t:
                self.drop_count += 1
                self.next_drop_t = now_ms + self.interval_ms / math.sqrt(self.drop_count)
                return True
            return False
        self.above_since = None
        self.drop_count = 0
        return False


@dataclass
class FlowState:
    flow_id: int
    rtt_ms: float
    is_mice: bool = False
    cwnd: float = 6.0
    ssthresh: float = 32.0
    w_max: float = 6.0
    time_since_loss_ms: float = 0.0
    send_credit: float = 0.0
    last_signal_t: float = -1000.0
    # BBR-like state
    btl_bw: float = 0.12  # pkts / ms
    rt_prop: float = 40.0
    bbr_phase_idx: int = 0
    bbr_phase_t: float = 0.0
    recent_delivered: int = 0
    bw_samples: Deque[float] = None  # type: ignore[assignment]
    # Accounting
    offered_pkts: int = 0
    delivered_pkts: int = 0
    dropped_pkts: int = 0
    ecn_pkts: int = 0

    def __post_init__(self) -> None:
        self.rt_prop = self.rtt_ms
        if self.bw_samples is None:
            self.bw_samples = deque(maxlen=10)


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
    p99_queue_ms: float
    drop_rate: float
    ecn_mark_rate: float
    power_score: float


@dataclass
class SummaryRow:
    rtt_scenario: str
    cc: str
    aqm: str
    seeds: int
    mean_util: float
    mean_fairness: float
    ci95_fairness: float
    mean_avg_q_ms: float
    ci95_avg_q_ms: float
    mean_p95_q_ms: float
    mean_p99_q_ms: float
    mean_drop_rate: float
    mean_ecn_rate: float
    mean_power: float


def jains_index(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    s = sum(values)
    sq = sum(v * v for v in values)
    if sq == 0.0:
        return 0.0
    return (s * s) / (len(values) * sq)


def _mean_ci95(vals: List[float]) -> Tuple[float, float]:
    n = len(vals)
    if n == 0:
        return 0.0, 0.0
    m = sum(vals) / n
    if n == 1:
        return m, 0.0
    var = sum((x - m) ** 2 for x in vals) / (n - 1)
    se = math.sqrt(var / n)
    t_val = 2.776 if n <= 5 else 2.262
    return m, t_val * se


def _on_congestion_signal(flow: FlowState, cc: str, now_ms: float, buffer_pkts: int, is_ecn: bool = False) -> None:
    """Rate-limit congestion response to roughly one reduction per RTT window."""
    if now_ms - flow.last_signal_t < max(15.0, flow.rtt_ms * 0.6):
        return
    flow.last_signal_t = now_ms
    if cc == "reno":
        factor = 0.5 if not is_ecn else 0.7  # ECN avoids hard drop/timeout severity
        flow.ssthresh = max(2.0, flow.cwnd * factor)
        flow.cwnd = flow.ssthresh
    elif cc == "cubic":
        beta = 0.7 if not is_ecn else 0.8
        flow.w_max = max(2.0, flow.cwnd)
        flow.cwnd = max(2.0, flow.cwnd * beta)
        flow.ssthresh = flow.cwnd
        flow.time_since_loss_ms = 0.0
    elif cc == "bbr":
        # BBR mostly paces via BtlBw/RTprop, gently trims on real tail drop only.
        if not is_ecn:
            flow.btl_bw = max(0.05, flow.btl_bw * 0.92)


def _on_delivery(flow: FlowState, cc: str, sojourn_ms: float, buffer_pkts: int) -> None:
    flow.delivered_pkts += 1
    flow.recent_delivered += 1
    eff_rtt = max(1.0, flow.rtt_ms + sojourn_ms)
    if flow.rt_prop <= 0.0 or eff_rtt < flow.rt_prop:
        flow.rt_prop = eff_rtt
    if cc == "reno":
        if flow.cwnd < flow.ssthresh:
            flow.cwnd += 0.5
        else:
            flow.cwnd += 1.0 / max(1.0, flow.cwnd)
    elif cc == "cubic":
        c = 0.4
        beta = 0.7
        k = math.copysign(abs(flow.w_max * (1.0 - beta) / c) ** (1.0 / 3.0), flow.w_max * (1.0 - beta))
        t_sec = flow.time_since_loss_ms / 1000.0
        w_cubic = c * ((t_sec - k) ** 3) + flow.w_max
        ai_step = 1.0 / max(1.0, flow.cwnd)
        target = max(flow.cwnd + ai_step, flow.cwnd * 0.985 + w_cubic * 0.015)
        flow.cwnd = min(buffer_pkts * 1.6, max(2.0, target))
    elif cc == "bbr":
        # Target cwnd stays near 2 * BDP to absorb minor ACK bursts without bufferbloat.
        bdp = max(2.0, flow.btl_bw * max(5.0, flow.rt_prop))
        flow.cwnd = min(buffer_pkts * 1.4, max(4.0, 2.0 * bdp))


def run_simulation(
    cc: str = "reno",
    aqm: str = "droptail",
    rtt_ms_list: Sequence[float] = (40.0, 40.0, 40.0),
    rtt_scenario: Optional[str] = None,
    duration_ms: int = 12_000,
    tick_ms: float = 1.0,
    link_pkts_per_ms: float = 1.0,  # ~12 Mbps for 1500B packets
    buffer_pkts: int = 100,
    seed: int = 42,
    record_series: bool = False,
    series_interval_ms: int = 200,
) -> Tuple[SimResult, List[Dict[str, float]]]:
    """Discrete-time (1 ms) per-packet bottleneck simulation."""
    rng = random.Random(seed)
    scenario = rtt_scenario or (
        "homogeneous_40ms" if len(set(rtt_ms_list)) == 1 else "heterogeneous_20_100ms"
    )
    flows = [
        FlowState(
            flow_id=i,
            rtt_ms=float(r),
            is_mice=(scenario == "elephant_mice" and i == 0),
        )
        for i, r in enumerate(rtt_ms_list)
    ]

    # Shared queue for DropTail / RED / CoDel / CoDel+ECN; per-flow queues for FQ-CoDel
    shared_q: Deque[Packet] = deque()
    fq_queues: List[Deque[Packet]] = [deque() for _ in flows]
    fq_codel: List[CoDelState] = [CoDelState() for _ in flows]
    rr_idx = 0
    shared_codel = CoDelState()

    avg_q = 0.0
    red_min, red_max, red_pmax, red_wq = 18.0, 68.0, 0.10, 0.008

    queue_delays: List[float] = []
    window_delays: List[float] = []
    series: List[Dict[str, float]] = []

    total_offered = 0
    total_dropped = 0
    total_ecn = 0
    total_delivered = 0
    service_budget = 0.0
    t = 0.0
    steps = int(duration_ms / tick_ms)
    bw_window_ms = 100.0
    next_bw_update = bw_window_ms
    next_series_t = float(series_interval_ms)

    def current_q_len() -> int:
        return sum(len(q) for q in fq_queues) if aqm == "fq_codel" else len(shared_q)

    for _ in range(steps):
        t += tick_ms
        q_len_now = current_q_len()
        est_q_ms = q_len_now / link_pkts_per_ms if link_pkts_per_ms > 0 else 0.0

        # Periodic BBR bandwidth estimation window (every 100 ms)
        if cc == "bbr" and t >= next_bw_update:
            for f in flows:
                rate = f.recent_delivered / bw_window_ms
                f.recent_delivered = 0
                f.bw_samples.append(max(0.05, rate))
                f.btl_bw = max(f.bw_samples)
                f.bbr_phase_t += bw_window_ms
                if f.bbr_phase_t >= max(40.0, f.rt_prop):
                    f.bbr_phase_t = 0.0
                    f.bbr_phase_idx = (f.bbr_phase_idx + 1) % len(BBR_PACING_CYCLE)
            next_bw_update += bw_window_ms

        # 1. Flow packet generation
        for f in flows:
            f.time_since_loss_ms += tick_ms
            if f.is_mice:
                # Bursty short web/API transfers: active 40% of each 500 ms cycle.
                cycle_pos = t % 500.0
                if cycle_pos > 200.0:
                    continue
            if cc == "bbr":
                gain = BBR_PACING_CYCLE[f.bbr_phase_idx]
                send_rate = f.btl_bw * gain
            else:
                eff_rtt = max(1.0, f.rtt_ms + est_q_ms)
                send_rate = f.cwnd / eff_rtt
            f.send_credit += send_rate * tick_ms
            pkts = int(f.send_credit)
            if pkts > 0:
                f.send_credit -= pkts
            for _p in range(pkts):
                total_offered += 1
                f.offered_pkts += 1
                q_total = current_q_len()
                avg_q = (1.0 - red_wq) * avg_q + red_wq * q_total

                drop = False
                if q_total >= buffer_pkts:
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
                    _on_congestion_signal(f, cc, t, buffer_pkts, is_ecn=False)
                else:
                    pkt = Packet(flow_id=f.flow_id, enqueue_t=t)
                    if aqm == "fq_codel":
                        fq_queues[f.flow_id].append(pkt)
                    else:
                        shared_q.append(pkt)

        # 2. Bottleneck drain
        service_budget += link_pkts_per_ms * tick_ms
        while service_budget >= 1.0:
            pkt: Optional[Packet] = None
            cd_state: Optional[CoDelState] = None

            if aqm == "fq_codel":
                picked = False
                for offset in range(len(fq_queues)):
                    idx = (rr_idx + offset) % len(fq_queues)
                    if fq_queues[idx]:
                        pkt = fq_queues[idx].popleft()
                        cd_state = fq_codel[idx]
                        rr_idx = (idx + 1) % len(fq_queues)
                        picked = True
                        break
                if not picked:
                    break
            else:
                if not shared_q:
                    break
                pkt = shared_q.popleft()
                cd_state = shared_codel

            assert pkt is not None and cd_state is not None
            sojourn = t - pkt.enqueue_t
            owner = flows[pkt.flow_id]

            if aqm in ("codel", "fq_codel"):
                if cd_state.should_signal(sojourn, t):
                    total_dropped += 1
                    owner.dropped_pkts += 1
                    _on_congestion_signal(owner, cc, t, buffer_pkts, is_ecn=False)
                    continue
            elif aqm == "codel_ecn":
                if cd_state.should_signal(sojourn, t):
                    pkt.ecn_marked = True
                    total_ecn += 1
                    owner.ecn_pkts += 1
                    _on_congestion_signal(owner, cc, t, buffer_pkts, is_ecn=True)

            queue_delays.append(sojourn)
            window_delays.append(sojourn)
            _on_delivery(owner, cc, sojourn, buffer_pkts)
            total_delivered += 1
            service_budget -= 1.0

        # 3. Record time-series snapshot
        if record_series and t >= next_series_t:
            w_avg = sum(window_delays) / len(window_delays) if window_delays else 0.0
            window_delays.clear()
            series.append({
                "t_ms": round(t, 1),
                "queue_ms": round(w_avg, 2),
                "queue_pkts": current_q_len(),
                "cwnd_0": round(flows[0].cwnd, 2),
                "cwnd_1": round(flows[1].cwnd, 2),
                "cwnd_2": round(flows[2].cwnd, 2),
            })
            next_series_t += series_interval_ms

    capacity_pkts = link_pkts_per_ms * duration_ms
    link_util = min(1.0, total_delivered / max(1.0, capacity_pkts))
    sorted_q = sorted(queue_delays) if queue_delays else [0.0]
    n_q = len(sorted_q)
    avg_q_ms = sum(sorted_q) / n_q
    p95_q_ms = sorted_q[int(0.95 * (n_q - 1))]
    p99_q_ms = sorted_q[int(0.99 * (n_q - 1))]

    fair_vals = [float(f.delivered_pkts) for f in flows if not f.is_mice]
    if len(fair_vals) < 2:
        fair_vals = [float(f.delivered_pkts) for f in flows]
    fair = jains_index(fair_vals)
    drop_rate = total_dropped / max(1, total_offered)
    ecn_rate = total_ecn / max(1, total_offered)
    power = link_util / (avg_q_ms + 1.0)

    res = SimResult(
        cc=cc,
        aqm=aqm,
        rtt_scenario=scenario,
        seed=seed,
        link_util=round(link_util, 4),
        jains_fairness=round(fair, 4),
        avg_queue_ms=round(avg_q_ms, 2),
        p95_queue_ms=round(p95_q_ms, 2),
        p99_queue_ms=round(p99_q_ms, 2),
        drop_rate=round(drop_rate, 5),
        ecn_mark_rate=round(ecn_rate, 5),
        power_score=round(power, 5),
    )
    return res, series


def run_suite(num_seeds: int = 5, duration_ms: int = 12_000) -> Tuple[List[SimResult], List[SummaryRow], Dict[str, List[Dict[str, float]]]]:
    raw: List[SimResult] = []
    summaries: List[SummaryRow] = []
    traces: Dict[str, List[Dict[str, float]]] = {}
    seeds = [42 + i * 17 for i in range(num_seeds)]

    for scenario, rtts in SCENARIOS.items():
        for cc in CC_LIST:
            for aqm in AQM_LIST:
                group: List[SimResult] = []
                for idx, s in enumerate(seeds):
                    rec = (scenario == "heterogeneous_20_100ms" and cc == "cubic" and idx == 0)
                    r, ts = run_simulation(
                        cc=cc, aqm=aqm, rtt_ms_list=rtts, rtt_scenario=scenario,
                        duration_ms=duration_ms, seed=s, record_series=rec,
                    )
                    group.append(r)
                    raw.append(r)
                    if rec:
                        traces[f"{cc}_{aqm}"] = ts

                fm, fc = _mean_ci95([g.jains_fairness for g in group])
                qm, qc = _mean_ci95([g.avg_queue_ms for g in group])
                summaries.append(SummaryRow(
                    rtt_scenario=scenario,
                    cc=cc,
                    aqm=aqm,
                    seeds=num_seeds,
                    mean_util=round(sum(g.link_util for g in group) / num_seeds, 4),
                    mean_fairness=round(fm, 4),
                    ci95_fairness=round(fc, 4),
                    mean_avg_q_ms=round(qm, 2),
                    ci95_avg_q_ms=round(qc, 2),
                    mean_p95_q_ms=round(sum(g.p95_queue_ms for g in group) / num_seeds, 2),
                    mean_p99_q_ms=round(sum(g.p99_queue_ms for g in group) / num_seeds, 2),
                    mean_drop_rate=round(sum(g.drop_rate for g in group) / num_seeds, 5),
                    mean_ecn_rate=round(sum(g.ecn_mark_rate for g in group) / num_seeds, 5),
                    mean_power=round(sum(g.power_score for g in group) / num_seeds, 5),
                ))

    # Also capture BBR + FQ-CoDel time series for comparison
    _, bbr_ts = run_simulation(
        cc="bbr", aqm="fq_codel", rtt_ms_list=SCENARIOS["heterogeneous_20_100ms"],
        rtt_scenario="heterogeneous_20_100ms", duration_ms=duration_ms, seed=42, record_series=True,
    )
    traces["bbr_fq_codel"] = bbr_ts
    return raw, summaries, traces


def _write_csv(path: Path, rows: Sequence[object]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()))  # type: ignore[arg-type]
        writer.writeheader()
        for r in rows:
            writer.writerow(asdict(r))  # type: ignore[arg-type]


def main() -> None:
    parser = argparse.ArgumentParser(description="congestion-lab v2.0 bottleneck queue simulator")
    parser.add_argument("--seeds", type=int, default=5, help="number of independent seeds per config")
    parser.add_argument("--duration-ms", type=int, default=12000, help="simulation duration in ms")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1] / "results")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    raw, summaries, traces = run_suite(num_seeds=args.seeds, duration_ms=args.duration_ms)
    _write_csv(args.out_dir / "experiment_results.csv", raw)
    _write_csv(args.out_dir / "summary_results.csv", summaries)
    (args.out_dir / "experiment_results.json").write_text(
        json.dumps([asdict(r) for r in summaries], indent=2) + "\n", encoding="utf-8"
    )
    (args.out_dir / "timeseries.json").write_text(json.dumps(traces, indent=2) + "\n", encoding="utf-8")

    print(f"Completed {len(raw)} runs -> {len(summaries)} summary rows ({args.seeds} seeds each).")
    for r in summaries:
        if r.rtt_scenario == "heterogeneous_20_100ms":
            print(
                f"{r.rtt_scenario:22} {r.cc:5} {r.aqm:10} "
                f"util={r.mean_util:.3f} fair={r.mean_fairness:.3f}+-{r.ci95_fairness:.3f} "
                f"q_avg={r.mean_avg_q_ms:5.1f}ms p99={r.mean_p99_q_ms:5.1f}ms "
                f"drop={r.mean_drop_rate:.4f} ecn={r.mean_ecn_rate:.4f}"
            )


if __name__ == "__main__":
    main()
