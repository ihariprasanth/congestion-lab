/* Interactive 60fps Bottleneck Packet-Queue Canvas + Real Multi-Seed Data Explorer */
(function () {
  const FLOW_COLORS = ['#22d3ee', '#34d399', '#f59e0b'];
  const netCanvas = document.getElementById('netCanvas');
  const sparkCanvas = document.getElementById('sparkCanvas');
  const nctx = netCanvas.getContext('2d');
  const sctx = sparkCanvas.getContext('2d');

  const ccSelect = document.getElementById('ccSelect');
  const aqmSelect = document.getElementById('aqmSelect');
  const scenSelect = document.getElementById('scenSelect');
  const bufSlider = document.getElementById('bufSlider');
  const bufLabel = document.getElementById('bufLabel');
  const btnToggle = document.getElementById('btnToggle');
  const btnReset = document.getElementById('btnReset');

  const kpiDelay = document.getElementById('kpiDelay');
  const kpiFair = document.getElementById('kpiFair');
  const kpiUtil = document.getElementById('kpiUtil');
  const kpiDrops = document.getElementById('kpiDrops');
  const kpiEcn = document.getElementById('kpiEcn');

  let running = true;
  let state = null;
  let lastFrame = performance.now();

  const initSim = () => {
    const scen = scenSelect.value;
    const rtts = scen === 'hom' ? [40, 40, 40] : scen === 'mice' ? [20, 60, 60] : [20, 60, 100];
    state = {
      t: 0,
      bufferMax: Number(bufSlider.value),
      flows: rtts.map((rtt, i) => ({
        id: i, rtt, isMice: scen === 'mice' && i === 0,
        cwnd: 8, ssthresh: 24, wmax: 8, btlBw: 0.36, credit: 0,
        delivered: 0, lastSig: -200,
      })),
      sharedQ: [],
      fqQ: [[], [], []],
      fqCod: [
        { above: null, cnt: 0, next: 0 },
        { above: null, cnt: 0, next: 0 },
        { above: null, cnt: 0, next: 0 },
      ],
      sharedCod: { above: null, cnt: 0, next: 0 },
      rr: 0,
      avgQ: 0,
      serviceBudget: 0,
      drops: 0,
      ecns: 0,
      delivered: 0,
      delayHist: [],
      inFlight: [],   // animated packets flying sender -> queue
      outFlight: [],  // animated packets flying queue -> receiver
      dropSparks: [], // visual red drop particles
      frameTick: 0,
      trace: [],
    };
    bufLabel.textContent = String(state.bufferMax);
  };

  const jains = (arr) => {
    const s = arr.reduce((a, b) => a + b, 0);
    const sq = arr.reduce((a, b) => a + b * b, 0);
    return sq === 0 ? 1 : (s * s) / (arr.length * sq);
  };

  const totalQ = () => (aqmSelect.value === 'fq_codel' ? state.fqQ.reduce((a, q) => a + q.length, 0) : state.sharedQ.length);

  const signalFlow = (f, isEcn) => {
    if (state.t - f.lastSig < Math.max(18, f.rtt * 0.55)) return;
    f.lastSig = state.t;
    const cc = ccSelect.value;
    if (cc === 'reno') {
      f.ssthresh = Math.max(2, f.cwnd * (isEcn ? 0.72 : 0.5));
      f.cwnd = f.ssthresh;
    } else if (cc === 'cubic') {
      f.wmax = Math.max(3, f.cwnd);
      f.cwnd = Math.max(2, f.cwnd * (isEcn ? 0.8 : 0.68));
    } else if (!isEcn) {
      f.btlBw = Math.max(0.28, f.btlBw * 0.94);
    }
  };

  const codelCheck = (cd, sojourn) => {
    if (sojourn > 5) {
      if (cd.above === null) { cd.above = state.t; return false; }
      if (state.t - cd.above >= 75 && state.t >= cd.next) {
        cd.cnt += 1;
        cd.next = state.t + 75 / Math.sqrt(cd.cnt);
        return true;
      }
      return false;
    }
    cd.above = null; cd.cnt = 0; return false;
  };

  const stepSim = () => {
    const cc = ccSelect.value;
    const aqm = aqmSelect.value;
    const dt = 4; // logical ms per frame tick
    state.t += dt;
    state.frameTick++;
    const qNow = totalQ();
    const estDelay = qNow;

    // 1. Senders emit packets
    for (const f of state.flows) {
      if (f.isMice && (state.t % 600) > 220) continue;
      let rate = cc === 'bbr' ? f.btlBw * (0.95 + 0.18 * Math.sin(state.t / 180 + f.id * 2)) : f.cwnd / Math.max(12, f.rtt + estDelay * 0.75);
      f.credit += rate * dt;
      while (f.credit >= 1) {
        f.credit -= 1;
        state.avgQ = 0.96 * state.avgQ + 0.04 * totalQ();
        let drop = totalQ() >= state.bufferMax;
        if (!drop && aqm === 'red') {
          const rmin = state.bufferMax * 0.22;
          const rmax = state.bufferMax * 0.72;
          if (state.avgQ >= rmax) drop = true;
          else if (state.avgQ > rmin) {
            const p = 0.12 * (state.avgQ - rmin) / (rmax - rmin);
            if (Math.random() < p) drop = true;
          }
        }
        if (drop) {
          state.drops++;
          signalFlow(f, false);
          state.dropSparks.push({ x: 252 + Math.random() * 14, y: 155 + (f.id - 1) * 44, vx: (Math.random() - 0.5) * 1.4, vy: -1.8 - Math.random() * 1.6, life: 1 });
        } else {
          const pkt = { f: f.id, enq: state.t, ecn: false };
          if (aqm === 'fq_codel') state.fqQ[f.id].push(pkt);
          else state.sharedQ.push(pkt);
          if (state.inFlight.length < 36) state.inFlight.push({ f: f.id, prog: 0 });
        }
      }
    }

    // 2. Drain bottleneck
    state.serviceBudget += 1.0 * dt;
    while (state.serviceBudget >= 1) {
      let pkt = null;
      let cd = null;
      if (aqm === 'fq_codel') {
        for (let off = 0; off < 3; off++) {
          const idx = (state.rr + off) % 3;
          if (state.fqQ[idx].length > 0) {
            pkt = state.fqQ[idx].shift();
            cd = state.fqCod[idx];
            state.rr = (idx + 1) % 3;
            break;
          }
        }
      } else if (state.sharedQ.length > 0) {
        pkt = state.sharedQ.shift();
        cd = state.sharedCod;
      }
      if (!pkt) break;
      const soj = state.t - pkt.enq;
      const owner = state.flows[pkt.f];
      if ((aqm === 'codel' || aqm === 'fq_codel') && codelCheck(cd, soj)) {
        state.drops++;
        signalFlow(owner, false);
        state.dropSparks.push({ x: 432, y: 140 + (Math.random() - 0.5) * 40, vx: 0.6, vy: -2.1, life: 1 });
        continue;
      }
      if (aqm === 'codel_ecn' && codelCheck(cd, soj)) {
        pkt.ecn = true;
        state.ecns++;
        signalFlow(owner, true);
      }
      state.delivered++;
      owner.delivered++;
      if (cc === 'reno') owner.cwnd = Math.min(state.bufferMax * 1.4, owner.cwnd + (owner.cwnd < owner.ssthresh ? 0.35 : 0.9 / Math.max(1, owner.cwnd)));
      else if (cc === 'cubic') owner.cwnd = Math.min(state.bufferMax * 1.5, owner.cwnd + 0.14);
      if (state.outFlight.length < 30 && Math.random() < 0.45) state.outFlight.push({ f: pkt.f, ecn: pkt.ecn, prog: 0 });
      state.serviceBudget -= 1;
    }

    // 3. Animate particles
    for (const p of state.inFlight) p.prog += 0.08;
    state.inFlight = state.inFlight.filter((p) => p.prog < 1);
    for (const p of state.outFlight) p.prog += 0.075;
    state.outFlight = state.outFlight.filter((p) => p.prog < 1);
    for (const d of state.dropSparks) { d.x += d.vx; d.y += d.vy; d.vy += 0.12; d.life -= 0.04; }
    state.dropSparks = state.dropSparks.filter((d) => d.life > 0);

    state.trace.push({
      sim_ms: state.t, cc: ccSelect.value, aqm: aqmSelect.value, scenario: scenSelect.value,
      buffer_packets: state.bufferMax, queue_packets: totalQ(), delivered: state.delivered,
      drops: state.drops, ecn_marks: state.ecns,
    });
    if (state.trace.length > 1800) state.trace.shift();

    if (state.frameTick % 2 === 0) {
      state.delayHist.push(totalQ());
      if (state.delayHist.length > 100) state.delayHist.shift();
    }
  };

  const drawNet = () => {
    const w = netCanvas.width, h = netCanvas.height;
    nctx.clearRect(0, 0, w, h);

    const aqm = aqmSelect.value;
    const senderX = 76;
    const qX = 278, qW = 200, qY = 66, qH = 178;
    const recvX = 682, recvY = 155;
    const senderYs = [68, 155, 242];

    // Wires from senders -> queue
    senderYs.forEach((sy, i) => {
      nctx.strokeStyle = 'rgba(148,163,184,0.22)';
      nctx.lineWidth = 2;
      nctx.beginPath();
      nctx.moveTo(senderX + 34, sy);
      nctx.lineTo(qX, aqm === 'fq_codel' ? 96 + i * 58 : 155);
      nctx.stroke();
    });
    // Wire from queue -> receiver
    nctx.strokeStyle = 'rgba(148,163,184,0.28)';
    nctx.lineWidth = 2.5;
    nctx.beginPath();
    nctx.moveTo(qX + qW, 155);
    nctx.lineTo(recvX - 36, recvY);
    nctx.stroke();

    // Animated incoming packets
    for (const p of state.inFlight) {
      const sy = senderYs[p.f];
      const ty = aqm === 'fq_codel' ? 96 + p.f * 58 : 155;
      const x = senderX + 34 + (qX - (senderX + 34)) * p.prog;
      const y = sy + (ty - sy) * p.prog;
      nctx.fillStyle = FLOW_COLORS[p.f];
      nctx.beginPath();
      nctx.arc(x, y, 4.3, 0, Math.PI * 2);
      nctx.fill();
    }

    // Animated outgoing packets
    for (const p of state.outFlight) {
      const x = qX + qW + (recvX - 36 - (qX + qW)) * p.prog;
      const y = 155;
      nctx.fillStyle = p.ecn ? '#a5f3fc' : FLOW_COLORS[p.f];
      nctx.beginPath();
      nctx.arc(x, y, p.ecn ? 5.2 : 4.2, 0, Math.PI * 2);
      nctx.fill();
      if (p.ecn) {
        nctx.strokeStyle = '#22d3ee';
        nctx.lineWidth = 1.6;
        nctx.beginPath();
        nctx.arc(x, y, 8.2, 0, Math.PI * 2);
        nctx.stroke();
      }
    }

    // Senders
    state.flows.forEach((f, i) => {
      const sy = senderYs[i];
      nctx.fillStyle = '#0f172a';
      nctx.strokeStyle = FLOW_COLORS[i];
      nctx.lineWidth = 2;
      nctx.beginPath();
      nctx.roundRect(senderX - 36, sy - 22, 72, 44, 10);
      nctx.fill(); nctx.stroke();
      nctx.fillStyle = '#f1f5f9';
      nctx.font = 'bold 11px JetBrains Mono, monospace';
      nctx.textAlign = 'center';
      nctx.fillText(`FLOW ${i}`, senderX, sy - 3);
      nctx.fillStyle = '#94a3b8';
      nctx.font = '10px JetBrains Mono, monospace';
      nctx.fillText(`${f.rtt}ms${f.isMice ? '·M' : ''}`, senderX, sy + 12);
    });

    // Bottleneck Queue Container
    nctx.fillStyle = '#0b121c';
    nctx.strokeStyle = '#334155';
    nctx.lineWidth = 2;
    nctx.beginPath();
    nctx.roundRect(qX, qY, qW, qH, 12);
    nctx.fill(); nctx.stroke();

    nctx.fillStyle = '#cbd5e1';
    nctx.font = 'bold 10.5px JetBrains Mono, monospace';
    nctx.textAlign = 'center';
    nctx.fillText(`${aqm.toUpperCase()} (${totalQ()}/${state.bufferMax})`, qX + qW / 2, qY - 10);

    if (aqm === 'fq_codel') {
      const laneH = 44;
      for (let i = 0; i < 3; i++) {
        const ly = qY + 14 + i * 54;
        nctx.fillStyle = '#111b2a';
        nctx.fillRect(qX + 12, ly, qW - 24, laneH);
        const capPerLane = Math.max(10, state.bufferMax / 3);
        const count = state.fqQ[i].length;
        const fillW = Math.min(qW - 28, (count / capPerLane) * (qW - 28));
        nctx.fillStyle = FLOW_COLORS[i];
        nctx.fillRect(qX + qW - 14 - fillW, ly + 8, fillW, laneH - 16);
        nctx.fillStyle = '#cbd5e1';
        nctx.font = '9.5px JetBrains Mono, monospace';
        nctx.textAlign = 'left';
        nctx.fillText(`Q${i}: ${count}`, qX + 16, ly + 25);
      }
    } else {
      // Single shared queue stacked vertically as mini packet chips
      const maxCols = 14, maxRows = 8;
      const shown = state.sharedQ.slice(0, maxCols * maxRows);
      const cellW = (qW - 22) / maxCols, cellH = (qH - 22) / maxRows;
      shown.forEach((pkt, idx) => {
        const col = Math.floor(idx / maxRows);
        const row = idx % maxRows;
        nctx.fillStyle = pkt.ecn ? '#a5f3fc' : FLOW_COLORS[pkt.f];
        nctx.fillRect(qX + qW - 11 - (col + 1) * cellW + 1, qY + 11 + row * cellH + 1, cellW - 2.5, cellH - 2.5);
      });
    }

    // Receiver
    nctx.fillStyle = '#0f172a';
    nctx.strokeStyle = '#64748b';
    nctx.lineWidth = 2;
    nctx.beginPath();
    nctx.roundRect(recvX - 36, recvY - 30, 72, 60, 12);
    nctx.fill(); nctx.stroke();
    nctx.fillStyle = '#f1f5f9';
    nctx.font = 'bold 11px JetBrains Mono, monospace';
    nctx.textAlign = 'center';
    nctx.fillText('SINK', recvX, recvY - 3);
    nctx.fillStyle = '#34d399';
    nctx.font = '10px JetBrains Mono, monospace';
    nctx.fillText(`${state.delivered}`, recvX, recvY + 13);

    // Drop sparks
    for (const d of state.dropSparks) {
      nctx.fillStyle = `rgba(251, 113, 133, ${d.life.toFixed(2)})`;
      nctx.beginPath();
      nctx.arc(d.x, d.y, 4, 0, Math.PI * 2);
      nctx.fill();
    }
  };

  const drawSpark = () => {
    const w = sparkCanvas.width, h = sparkCanvas.height;
    sctx.clearRect(0, 0, w, h);
    const padL = 36, padR = 14, padT = 22, padB = 26;
    const pw = w - padL - padR, ph = h - padT - padB;
    const maxY = Math.max(25, state.bufferMax + 8);

    // Grid + 5ms CoDel target line
    sctx.strokeStyle = '#1e293b';
    sctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = padT + ph - (i / 4) * ph;
      sctx.beginPath(); sctx.moveTo(padL, y); sctx.lineTo(w - padR, y); sctx.stroke();
      sctx.fillStyle = '#64748b'; sctx.font = '9.5px JetBrains Mono, monospace'; sctx.textAlign = 'right';
      sctx.fillText(`${Math.round(maxY * (i / 4))}`, padL - 6, y + 3);
    }
    const ty = padT + ph - (5 / maxY) * ph;
    sctx.setLineDash([4, 4]);
    sctx.strokeStyle = '#34d399';
    sctx.beginPath(); sctx.moveTo(padL, ty); sctx.lineTo(w - padR, ty); sctx.stroke();
    sctx.setLineDash([]);

    if (state.delayHist.length > 1) {
      sctx.strokeStyle = '#22d3ee';
      sctx.lineWidth = 2.2;
      sctx.beginPath();
      state.delayHist.forEach((v, idx) => {
        const x = padL + (idx / 99) * pw;
        const y = padT + ph - (Math.min(maxY, v) / maxY) * ph;
        if (idx === 0) sctx.moveTo(x, y); else sctx.lineTo(x, y);
      });
      sctx.stroke();
    }
    sctx.fillStyle = '#64748b'; sctx.font = '9.5px JetBrains Mono, monospace'; sctx.textAlign = 'center';
    sctx.fillText('rolling time →', padL + pw / 2, h - 8);
  };

  const updateKpis = () => {
    kpiDelay.textContent = `${totalQ().toFixed(1)} ms`;
    const fairVals = state.flows.filter((f) => !f.isMice).map((f) => f.delivered);
    kpiFair.textContent = jains(fairVals.length >= 2 ? fairVals : state.flows.map((f) => f.delivered)).toFixed(3);
    const util = state.t > 0 ? Math.min(100, (state.delivered / state.t) * 100) : 0;
    kpiUtil.textContent = `${util.toFixed(0)}%`;
    kpiDrops.textContent = String(state.drops);
    kpiEcn.textContent = String(state.ecns);
  };

  const loop = (now) => {
    if (running && now - lastFrame > 30) {
      stepSim();
      drawNet();
      drawSpark();
      updateKpis();
      lastFrame = now;
    }
    requestAnimationFrame(loop);
  };

  [ccSelect, aqmSelect, scenSelect].forEach((el) => el.addEventListener('change', initSim));
  bufSlider.addEventListener('input', () => {
    bufLabel.textContent = bufSlider.value;
    state.bufferMax = Number(bufSlider.value);
  });
  btnReset.addEventListener('click', initSim);
  document.getElementById('btnTraceCsv').addEventListener('click', () => {
    const blob = new Blob([window.traceCsv(state.trace)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'congestion-live-trace.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  btnToggle.addEventListener('click', () => {
    running = !running;
    btnToggle.textContent = running ? 'Pause ❚❚' : 'Play ▶';
  });

  initSim();
  requestAnimationFrame(loop);

  // Chart tabs
  const img = document.getElementById('activeChartImg');
  const capEl = document.getElementById('activeChartCaption');
  document.querySelectorAll('.tab[data-chart]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab[data-chart]').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      img.src = `./charts/${btn.getAttribute('data-chart')}`;
      capEl.textContent = btn.getAttribute('data-caption');
    });
  });

  // Real CSV table explorer
  const data = window.CONGESTION_DATA;
  const wrap = document.getElementById('summaryTableWrap');
  const tblScenario = document.getElementById('tblScenario');
  const tblCc = document.getElementById('tblCc');

  const renderTable = () => {
    if (!data || !data.summary || !wrap) return;
    const rows = data.summary
      .filter((r) => r.rtt_scenario === tblScenario.value && (tblCc.value === 'all' || r.cc === tblCc.value))
      .sort((a, b) => Number(b.mean_power) - Number(a.mean_power));
    const bestPower = rows.length ? Number(rows[0].mean_power) : -1;
    wrap.innerHTML = `<table>
      <thead><tr><th>CC</th><th>AQM</th><th>Util</th><th>Fairness (95% CI)</th><th>Avg Delay</th><th>p99 Delay</th><th>Drop %</th><th>ECN %</th><th>Power</th></tr></thead>
      <tbody>${rows.map((r) => `
        <tr class="${Number(r.mean_power) === bestPower ? 'highlight' : ''}">
          <td>${r.cc.toUpperCase()}</td>
          <td>${r.aqm}</td>
          <td>${(Number(r.mean_util) * 100).toFixed(1)}%</td>
          <td>${Number(r.mean_fairness).toFixed(3)} ± ${Number(r.ci95_fairness).toFixed(3)}</td>
          <td>${Number(r.mean_avg_q_ms).toFixed(1)} ms</td>
          <td>${Number(r.mean_p99_q_ms).toFixed(1)} ms</td>
          <td>${(Number(r.mean_drop_rate) * 100).toFixed(2)}%</td>
          <td>${(Number(r.mean_ecn_rate) * 100).toFixed(2)}%</td>
          <td>${Number(r.mean_power).toFixed(4)}</td>
        </tr>`).join('')}</tbody>
    </table>`;
  };
  if (tblScenario && tblCc) {
    tblScenario.addEventListener('change', renderTable);
    tblCc.addEventListener('change', renderTable);
    renderTable();
  }
})();
