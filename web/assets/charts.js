/* ==========================================================================
   青盾 · 轻量 SVG 图表库（无第三方依赖，便于离线演示）
   提供：折线面积图 / 环形图 / 仪表盘 / PR 曲线
   ========================================================================== */
(function (global) {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";

  function el(tag, attrs, children) {
    const node = document.createElementNS(NS, tag);
    for (const k in attrs || {}) {
      if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    }
    (children || []).forEach((c) => c && node.appendChild(c));
    return node;
  }

  function text(x, y, str, opts) {
    const t = el("text", {
      x: x,
      y: y,
      fill: (opts && opts.fill) || "#7e8ba1",
      "font-size": (opts && opts.size) || 11,
      "text-anchor": (opts && opts.anchor) || "start",
      "font-weight": (opts && opts.weight) || 400,
      "font-family": "inherit",
    });
    t.textContent = str;
    return t;
  }

  function mount(host, svg) {
    host.innerHTML = "";
    host.appendChild(svg);
  }

  /* ------------------------------------------------------------ 折线面积图 */
  function line(host, cfg) {
    const w = Math.max(420, host.clientWidth || 760);
    const h = cfg.height || 230;
    const pad = { l: 34, r: 14, t: 16, b: 26 };
    const innerW = w - pad.l - pad.r;
    const innerH = h - pad.t - pad.b;
    const labels = cfg.labels || [];
    const series = cfg.series || [];

    let max = 0;
    series.forEach((s) => s.data.forEach((v) => (max = Math.max(max, v))));
    max = max * 1.18 || 10;
    const yTicks = 4;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, height: h });
    const defs = el("defs", {});
    series.forEach((s, i) => {
      const g = el("linearGradient", { id: `qs-grad-${i}-${Math.random().toString(36).slice(2, 7)}`, x1: 0, y1: 0, x2: 0, y2: 1 });
      g.appendChild(el("stop", { offset: "0%", "stop-color": s.color, "stop-opacity": 0.34 }));
      g.appendChild(el("stop", { offset: "100%", "stop-color": s.color, "stop-opacity": 0.01 }));
      s._grad = g.id;
      defs.appendChild(g);
    });
    svg.appendChild(defs);

    for (let i = 0; i <= yTicks; i++) {
      const y = pad.t + (innerH * i) / yTicks;
      svg.appendChild(el("line", { x1: pad.l, y1: y, x2: w - pad.r, y2: y, stroke: "#1b2433", "stroke-dasharray": i === yTicks ? "0" : "3 5" }));
      svg.appendChild(text(pad.l - 8, y + 4, Math.round(max - (max * i) / yTicks), { anchor: "end", size: 10 }));
    }

    const stepX = labels.length > 1 ? innerW / (labels.length - 1) : innerW;
    const px = (i) => pad.l + i * stepX;
    const py = (v) => pad.t + innerH - (v / max) * innerH;

    labels.forEach((lb, i) => {
      if (labels.length > 8 && i % 2 !== 0) return;
      svg.appendChild(text(px(i), h - 8, lb, { anchor: "middle", size: 10 }));
    });

    series.forEach((s) => {
      const pts = s.data.map((v, i) => [px(i), py(v)]);
      const dart = pts.map((p, i) => (i === 0 ? `M${p[0]},${p[1]}` : `L${p[0]},${p[1]}`)).join(" ");
      svg.appendChild(el("path", { d: `${dart} L${pts[pts.length - 1][0]},${pad.t + innerH} L${pts[0][0]},${pad.t + innerH} Z`, fill: `url(#${s._grad})` }));
      svg.appendChild(el("path", { d: dart, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      pts.forEach((p, i) => {
        const c = el("circle", { cx: p[0], cy: p[1], r: 2.6, fill: "#0a0d14", stroke: s.color, "stroke-width": 1.6 });
        const t = el("title", {});
        t.textContent = `${labels[i]} ${s.name} ${s.data[i]}`;
        c.appendChild(t);
        svg.appendChild(c);
      });
    });

    mount(host, svg);
  }

  /* ------------------------------------------------------------ 环形图 */
  function donut(host, cfg) {
    const size = Math.min(240, host.clientWidth || 240);
    const r = 66;
    const cx = size / 2;
    const cy = size / 2;
    const C = 2 * Math.PI * r;
    const total = cfg.items.reduce((a, b) => a + b.value, 0) || 1;
    const svg = el("svg", { viewBox: `0 0 ${size} ${size}`, height: size });

    svg.appendChild(el("circle", { cx, cy, r, fill: "none", stroke: "#1a2231", "stroke-width": 16 }));

    let offset = 0;
    cfg.items.forEach((it) => {
      const frac = it.value / total;
      if (frac <= 0) return;
      const len = Math.max(0, frac * C - 2);
      const c = el("circle", {
        cx, cy, r,
        fill: "none",
        stroke: it.color,
        "stroke-width": 16,
        "stroke-dasharray": `${len} ${C - len}`,
        "stroke-dashoffset": -offset,
        transform: `rotate(-90 ${cx} ${cy})`,
        "stroke-linecap": "butt",
      });
      const t = el("title", {});
      t.textContent = `${it.name} ${it.value}`;
      c.appendChild(t);
      svg.appendChild(c);
      offset += frac * C;
    });

    svg.appendChild(text(cx, cy - 2, cfg.centerValue != null ? cfg.centerValue : total, { anchor: "middle", size: 24, weight: 700, fill: "#e9eff9" }));
    svg.appendChild(text(cx, cy + 18, cfg.centerLabel || "笔", { anchor: "middle", size: 11 }));
    mount(host, svg);
  }

  /* ------------------------------------------------------------ 仪表盘 */
  function gauge(host, cfg) {
    const w = 190;
    const h = 128;
    const cx = w / 2;
    const cy = 104;
    const r = 74;
    const score = Math.max(0, Math.min(100, cfg.score || 0));
    const arc = (from, to) => {
      const p = (deg) => {
        const rad = ((deg - 180) * Math.PI) / 180;
        return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
      };
      const a = p(from);
      const b = p(to);
      const large = to - from > 180 ? 1 : 0;
      return `M${a[0]},${a[1]} A${r},${r} 0 ${large} 1 ${b[0]},${b[1]}`;
    };
    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, height: h });
    svg.appendChild(el("path", { d: arc(0, 180), fill: "none", stroke: "#1b2433", "stroke-width": 12, "stroke-linecap": "round" }));
    const deg = (score / 100) * 180;
    if (deg > 0.5) {
      svg.appendChild(el("path", { d: arc(0, deg), fill: "none", stroke: cfg.color || "#e0142c", "stroke-width": 12, "stroke-linecap": "round" }));
    }
    const rad = ((deg - 180) * Math.PI) / 180;
    svg.appendChild(el("circle", { cx: cx + r * Math.cos(rad), cy: cy + r * Math.sin(rad), r: 5, fill: "#fff", stroke: cfg.color || "#e0142c", "stroke-width": 3 }));
    svg.appendChild(text(cx, cy - 16, cfg.label || "", { anchor: "middle", size: 10.5 }));
    mount(host, svg);
  }

  /* ------------------------------------------------------------ PR 曲线 */
  function prCurve(host, cfg) {
    const w = Math.max(360, host.clientWidth || 520);
    const h = 240;
    const pad = { l: 38, r: 16, t: 16, b: 30 };
    const innerW = w - pad.l - pad.r;
    const innerH = h - pad.t - pad.b;
    const sweep = cfg.sweep || [];
    const xmin = sweep.length ? sweep[0].threshold : 20;
    const xmax = sweep.length ? sweep[sweep.length - 1].threshold : 95;
    const X = (t) => pad.l + ((t - xmin) / (xmax - xmin)) * innerW;
    const Y = (v) => pad.t + innerH - v * innerH;

    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, height: h });
    for (let i = 0; i <= 4; i++) {
      const y = pad.t + (innerH * i) / 4;
      svg.appendChild(el("line", { x1: pad.l, y1: y, x2: w - pad.r, y2: y, stroke: "#1b2433", "stroke-dasharray": "3 5" }));
      svg.appendChild(text(pad.l - 8, y + 4, `${(1 - i / 4) * 100}%`, { anchor: "end", size: 10 }));
    }
    for (let t = xmin; t <= xmax; t += 15) {
      svg.appendChild(text(X(t), h - 10, `≥${t}`, { anchor: "middle", size: 10 }));
    }

    const draw = (key, color) => {
      const d = sweep.map((s, i) => `${i ? "L" : "M"}${X(s.threshold)},${Y(s[key])}`).join(" ");
      svg.appendChild(el("path", { d, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round" }));
      sweep.forEach((s) => {
        const c = el("circle", { cx: X(s.threshold), cy: Y(s[key]), r: 2.2, fill: color });
        const t = el("title", {});
        t.textContent = `阈值 ${s.threshold} · ${key === "precision" ? "精确率" : "召回率"} ${(s[key] * 100).toFixed(1)}%`;
        c.appendChild(t);
        svg.appendChild(c);
      });
    };
    draw("precision", "#4b8ef7");
    draw("recall", "#2fd180");

    if (cfg.marker) {
      const x = X(cfg.marker);
      svg.appendChild(el("line", { x1: x, y1: pad.t, x2: x, y2: pad.t + innerH, stroke: "#e0142c", "stroke-dasharray": "4 4", "stroke-width": 1.4 }));
      svg.appendChild(text(x + 5, pad.t + 12, "当前阈值", { size: 10, fill: "#ff8d9b" }));
    }
    mount(host, svg);
  }

  global.QSChart = { line, donut, gauge, prCurve };
})(window);
