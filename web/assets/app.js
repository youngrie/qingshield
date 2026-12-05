/* ==========================================================================
   青盾 QingShield · 前端逻辑
   原生 JS + 自研 SVG 图表，无构建步骤、无 CDN 依赖，断网可演示
   ========================================================================== */
(function () {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const api = async (path, opt) => {
    const res = await fetch(path, opt);
    if (!res.ok) throw new Error(`${path} ${res.status}`);
    return res.json();
  };
  const post = (path, body) =>
    api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

  const COLOR = { PASS: "#2fd180", WARN: "#e9c46a", STEPUP: "#f4a261", MANUAL: "#ff6b6b", BLOCK: "#e0142c" };
  const BAND_NAME = { PASS: "低风险", WARN: "关注", STEPUP: "中风险", MANUAL: "高风险", BLOCK: "极高风险" };
  const SCENARIOS = [
    { key: "normal", name: "日常消费", desc: "咖啡 / 外卖" },
    { key: "shuadan", name: "刷单返利", desc: "垫付任务" },
    { key: "game", name: "游戏交易", desc: "私下买皮肤" },
    { key: "kefu", name: "冒充客服", desc: "退款验证资金" },
    { key: "takeover", name: "账户被盗", desc: "改密 + 陌生设备" },
    { key: "zhaopin", name: "境外招工", desc: "中介费" },
    { key: "rent", name: "大额房租", desc: "检验误报" },
  ];

  const fmtMoney = (v) => {
    v = Number(v) || 0;
    if (v >= 1e8) return (v / 1e8).toFixed(2) + " 亿";
    if (v >= 1e4) return (v / 1e4).toFixed(1) + " 万";
    return v.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
  };
  const fmtInt = (v) => (Number(v) || 0).toLocaleString("zh-CN");
  const pct = (v, d) => ((Number(v) || 0) * 100).toFixed(d == null ? 1 : d) + "%";
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const state = { meta: null, overview: null, graph: null, model: null, scenario: "game", loaded: {}, caseQ: "" };

  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.classList.add("on");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.remove("on"), 2200);
  }

  /* ---------------------------------------------------------------- 导航 */
  function activate(view) {
    const btn = document.querySelector(`#tabs button[data-view="${view}"]`);
    if (!btn) return;
    btn.click();
  }

  function initTabs() {
    $("#tabs").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-view]");
      if (!btn) return;
      const view = btn.dataset.view;
      history.replaceState(null, "", "#" + view);
      $$("#tabs button").forEach((b) => b.classList.toggle("active", b === btn));
      $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
      if (!state.loaded[view]) {
        state.loaded[view] = true;
        if (view === "graph") loadGraph();
        if (view === "cases") loadCases();
        if (view === "model") loadModel();
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  /* ---------------------------------------------------------------- 驾驶舱 */
  async function loadOverview() {
    const d = await api("/api/overview");
    state.overview = d;
    renderKpi(d.kpi);
    renderTrend(d.trend);
    renderLevels(d.distribution);
    renderBars($("#sceneBars"), d.scenes.map((s) => ({ name: s.scene, value: s.count, text: `${s.count} 笔` })), "#e0142c");
    renderBars($("#segBars"), d.segments.map((s) => ({ name: s.segment, value: s.rate, text: `${s.rate}%` })), "#4b8ef7", 30);
    renderBars(
      $("#cityBars"),
      d.cities.map((c) => ({ name: c.city, value: c.amount, text: fmtMoney(c.amount) })),
      "#f4a261"
    );
    renderFeed(d.alerts);
    renderBands(d.distribution);
    $("#metaText").textContent = `QS-Risk-v1.0 · 数据截止 ${new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}`;
  }

  function renderKpi(k) {
    const flagRate = k.total ? (k.flagged / k.total) * 100 : 0;
    const items = [
      { label: "近 7 日交易", value: fmtInt(k.total), unit: "笔", foot: `总额 ${fmtMoney(k.amount)} 元`, color: "#4b8ef7" },
      { label: "识别的高风险交易", value: fmtInt(k.flagged), unit: "笔", foot: `占全部 <b>${flagRate.toFixed(1)}%</b>`, color: "#e9c46a" },
      { label: "实时阻断", value: fmtInt(k.blocked), unit: "笔", foot: `人工复核 ${k.manual} 笔`, color: "#e0142c" },
      { label: "拦截 / 挽损金额", value: fmtMoney(k.saved), unit: "元", foot: `含人工复核拦下的资金`, color: "#f4a261" },
      { label: "需关注客户", value: fmtInt(k.high_users), unit: "/ " + fmtInt(k.users_total), foot: `青年客群为主`, color: "#38bdf8" },
      { label: "模型精确率", value: pct(k.precision), unit: "", foot: `召回率 <b>${pct(k.recall)}</b> · 误报率 ${pct(k.fpr, 2)}`, color: "#2fd180" },
    ];
    $("#kpiRow").innerHTML = items
      .map(
        (i) => `<div class="kpi" style="--accent:${i.color}">
          <div class="label">${i.label}</div>
          <div class="value">${i.value}<small>${i.unit}</small></div>
          <div class="foot">${i.foot}</div>
        </div>`
      )
      .join("");
  }

  function renderTrend(trend) {
    QSChart.line($("#trendChart"), {
      labels: trend.map((t) => t.date),
      series: [
        { name: "交易总量", color: "#4b8ef7", data: trend.map((t) => t.total) },
        { name: "预警笔数", color: "#e0142c", data: trend.map((t) => t.flagged) },
      ],
      height: 236,
    });
  }

  function renderLevels(dist) {
    const items = dist.filter((d) => d.count > 0).map((d) => ({ name: d.level, value: d.count, color: COLOR[d.code] || "#556" }));
    QSChart.donut($("#levelDonut"), { items, centerValue: fmtInt(dist.reduce((a, b) => a + b.count, 0)), centerLabel: "笔交易" });
    $("#levelList").innerHTML = dist
      .map(
        (d) => `<div class="between" style="padding:5px 0;border-bottom:1px solid var(--line-soft)">
          <span class="badge b-${d.code}"><i></i>${d.level}</span>
          <span class="mono" style="color:var(--text)">${fmtInt(d.count)}</span>
          <span class="small muted" style="width:44px;text-align:right">${((d.count / Math.max(1, dist.reduce((a, b) => a + b.count, 0))) * 100).toFixed(1)}%</span>
        </div>`
      )
      .join("");
  }

  function renderBars(host, items, color, maxOverride) {
    if (!host) return;
    const max = maxOverride || Math.max.apply(null, items.map((i) => i.value).concat([1]));
    host.innerHTML = items
      .map(
        (i) => `<div class="bar-item">
          <div class="top"><span>${esc(i.name)}</span><span>${i.text != null ? i.text : fmtInt(i.value)}</span></div>
          <div class="track"><i style="width:${Math.max(3, (i.value / max) * 100)}%;background:linear-gradient(90deg,${color},${color}88)"></i></div>
        </div>`
      )
      .join("");
  }

  function renderFeed(alerts) {
    $("#alertFeed").innerHTML = alerts
      .map(
        (a) => `<div class="feed-item" data-id="${a.id}">
          <div class="score-chip" style="--chip-bg:${hexA(a.color, 0.16)};--chip-fg:${a.color}">${Math.round(a.score)}</div>
          <div style="min-width:0">
            <div class="who">${esc(a.user)} · <span class="muted">${esc(a.segment)}</span> → ${esc(a.payee)}</div>
            <div class="why">${esc(a.reason)}</div>
          </div>
          <div class="amt">${fmtMoney(a.amount)}<small>${esc(a.ts.slice(11, 16))}</small></div>
        </div>`
      )
      .join("");
    $$("#alertFeed .feed-item").forEach((el) =>
      el.addEventListener("click", () => openTxn(el.dataset.id))
    );
  }

  function renderBands(dist) {
    $("#bandTable").innerHTML = `<table class="tbl">
      <thead><tr><th>等级</th><th>区间</th><th>处置动作</th><th style="text-align:right">SLA</th></tr></thead>
      <tbody>${dist
        .map(
          (d) => `<tr>
            <td><span class="badge b-${d.code}"><i></i>${d.level}</span></td>
            <td class="mono">${d.min} – ${d.max}</td>
            <td>${esc(d.action)}</td>
            <td class="num">${esc(d.sla)}</td>
          </tr>`
        )
        .join("")}</tbody></table>`;
  }

  function hexA(hex, a) {
    const h = hex.replace("#", "");
    const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  /* ---------------------------------------------------------------- 交易抽屉 */
  async function openTxn(id) {
    const d = await api(`/api/transactions/${id}`);
    const color = COLOR[d.band.code] || "#e0142c";
    $("#drawerTitle").textContent = `${d.user_name} → ${d.payee_name}`;
    $("#drawerSub").textContent = `${d.ts} · ${d.txn_no} · ${d.channel}`;
    $("#drawerBody").innerHTML = `
      <div class="between" style="margin-bottom:14px">
        <div>
          <div class="mono" style="font-size:30px;color:${color};font-weight:700">${d.score.toFixed(1)}<span class="small muted"> / 100</span></div>
          <div class="small muted">综合风险分</div>
        </div>
        <div style="text-align:right">
          <span class="badge b-${d.band.code}"><i></i>${d.band.level}</span>
          <div class="small muted" style="margin-top:6px">${esc(d.band.action)}</div>
        </div>
      </div>

      <dl class="kv">
        <dt>交易金额</dt><dd style="font-size:16px;color:var(--text)">${fmtMoney(d.amount)} 元</dd>
        <dt>客户画像</dt><dd>${esc(d.user_name)} · ${d.age} 岁 · ${esc(d.occupation)} · ${esc(d.city)}（${esc(d.segment)}）</dd>
        <dt>收款方</dt><dd>${esc(d.payee_name)} · ${esc(d.bank)} · 开户 ${d.opened_days} 天 · 被举报 ${d.report_count} 次</dd>
        <dt>账户号</dt><dd class="mono">${esc(d.payee_account)}</dd>
        <dt>备注</dt><dd>${esc(d.remark || "—")}</dd>
      </dl>

      ${d.rule_hits.length ? `<div class="hr"></div><div class="small muted" style="margin-bottom:8px">命中硬规则</div>
        <div class="wrap">${d.rule_hits.map((r) => `<span class="badge b-BLOCK"><i></i>${esc(r.code)} ${esc(r.name)}</span>`).join("")}</div>` : ""}

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">特征贡献（归因）</div>
      ${d.features
        .filter((f) => f.contribution > 0.004)
        .sort((a, b) => b.contribution - a.contribution)
        .slice(0, 7)
        .map(
          (f) => `<div class="bar-item" style="margin-bottom:9px">
            <div class="top"><span>${esc(f.name)} <span class="muted">×${f.value.toFixed(2)}</span></span><span>${(f.contribution * 100).toFixed(1)}</span></div>
            <div class="track"><i style="width:${Math.min(100, f.contribution * 320)}%;background:linear-gradient(90deg,${color},${hexA(color, 0.45)})"></i></div>
            <div class="small muted" style="margin-top:3px">${esc(f.detail)}</div>
          </div>`
        )
        .join("")}

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">客户侧提示（已推送 App）</div>
      <ul class="explain-list">${(d.explain.customer || []).map((t) => `<li>${esc(t)}</li>`).join("")}</ul>

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">相似诈骗剧本</div>
      ${(d.cases || [])
        .map(
          (c) => `<div class="gang-card" style="margin-bottom:8px">
            <div class="row1"><b>${esc(c.title)}</b></div>
            <div class="row2">${esc(c.advice)}</div>
          </div>`
        )
        .join("") || '<div class="small muted">无高相似案例</div>'}
    `;
    $("#mask").classList.add("on");
    $("#drawer").classList.add("on");
  }

  function closeDrawer() {
    $("#mask").classList.remove("on");
    $("#drawer").classList.remove("on");
  }

  /* ---------------------------------------------------------------- 实时评分 */
  function initScore() {
    $("#scenarioChips").innerHTML = SCENARIOS.map(
      (s) => `<button class="chip${s.key === state.scenario ? " on" : ""}" data-key="${s.key}">${s.name}<span class="muted"> · ${s.desc}</span></button>`
    ).join("");

    $("#scenarioChips").addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      state.scenario = chip.dataset.key;
      $$("#scenarioChips .chip").forEach((c) => c.classList.toggle("on", c === chip));
      $("#inAmount").value = "";
      $("#inRemark").value = "";
    });

    $("#btnScore").addEventListener("click", doScore);
  }

  async function doScore() {
    const btn = $("#btnScore");
    btn.disabled = true;
    btn.textContent = "评分中…";
    const body = { scenario: state.scenario };
    if ($("#inAmount").value) body.amount = Number($("#inAmount").value);
    if ($("#inRemark").value) body.remark = $("#inRemark").value;
    if ($("#inChannel").value) body.channel = $("#inChannel").value;
    try {
      const d = await post("/api/score/save", body);
      renderScore(d);
      await loadOverview();
    } catch (err) {
      toast("评分失败：" + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "评分并写入流水";
    }
  }

  function renderScore(d) {
    const color = COLOR[d.decision] || "#e0142c";
    $("#scoreEmpty").style.display = "none";
    const host = $("#scoreResult");
    host.style.display = "block";
    host.innerHTML = `
      <div class="score-hero">
        <div class="gauge" id="gaugeHost"></div>
        <div class="score-meta">
          <div class="big" style="color:${color}">${d.score.toFixed(1)}<small> / 100</small></div>
          <div style="margin-top:6px"><span class="badge b-${d.decision}"><i></i>${d.level}</span></div>
          <div class="action">${esc(d.action)}</div>
          <div class="sla">SLA ${esc(d.sla)} · 推理耗时 ${d.latency_ms} ms · 模型分 ${d.model_score.toFixed(1)}</div>
        </div>
      </div>

      <div class="hr"></div>
      <div class="between" style="margin-bottom:8px">
        <span class="small muted">交易要素</span>
        <span class="small muted">${esc(d.scenario)}</span>
      </div>
      <dl class="kv">
        <dt>客户</dt><dd>${esc(d.txn.user_name)} · ${esc(d.txn.segment)}</dd>
        <dt>收款方</dt><dd>${esc(d.txn.payee_name)}</dd>
        <dt>金额</dt><dd style="color:var(--text)">${fmtMoney(d.txn.amount)} 元</dd>
        <dt>备注</dt><dd>${esc(d.txn.remark || "—")}</dd>
      </dl>

      ${d.rule_hits.length ? `<div class="hr"></div><div class="small muted" style="margin-bottom:8px">命中硬规则（兜底抬升）</div>
        <div class="wrap">${d.rule_hits.map((r) => `<span class="badge b-MANUAL"><i></i>${esc(r.code)} ${esc(r.name)}</span>`).join("")}</div>` : ""}

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:10px">特征贡献度（为什么是这个分）</div>
      ${d.features
        .slice()
        .sort((a, b) => b.contribution - a.contribution)
        .slice(0, 6)
        .map(
          (f) => `<div class="bar-item" style="margin-bottom:10px">
            <div class="top"><span>${esc(f.name)} <span class="muted">权重 ${f.weight.toFixed(2)} × 强度 ${f.value.toFixed(2)}</span></span><span>${(f.contribution * 100).toFixed(1)}</span></div>
            <div class="track"><i style="width:${Math.min(100, f.contribution * 320)}%;background:linear-gradient(90deg,${color},${hexA(color, 0.4)})"></i></div>
            <div class="small muted" style="margin-top:3px">${esc(f.detail)}</div>
          </div>`
        )
        .join("")}

      <div class="hr"></div>
      <div class="between" style="margin-bottom:8px">
        <span class="small muted">解释视角</span>
        <div class="tab-switch" id="expSwitch">
          <button class="on" data-k="customer">客户版</button>
          <button data-k="analyst">风控版</button>
        </div>
      </div>
      <ul class="explain-list" id="expList"></ul>

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">处置建议</div>
      <div class="case-card" style="padding:12px 14px">
        <p style="color:var(--text-2)">${esc(d.explain.advice)}</p>
      </div>

      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">同款骗局（自动召回）</div>
      ${(d.cases || [])
        .map(
          (c) => `<div class="gang-card" style="margin-bottom:8px">
            <div class="row1"><b>${esc(c.title)}</b><span class="small muted">相似度 ${(c.similarity * 100).toFixed(0)}%</span></div>
            <div class="row2">${esc(c.signals)}</div>
          </div>`
        )
        .join("") || '<div class="small muted">未命中案例库</div>'}
    `;

    QSChart.gauge($("#gaugeHost"), { score: d.score, color: color, label: "综合风险分" });
    renderExplain(d, "customer");
    $("#expSwitch").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      $$("#expSwitch button").forEach((x) => x.classList.toggle("on", x === b));
      renderExplain(d, b.dataset.k);
    });
    toast(`已评分：${d.score.toFixed(1)} 分 · ${d.level}`);
  }

  function renderExplain(d, kind) {
    const lines = d.explain[kind] || [];
    $("#expList").innerHTML = lines.map((t) => `<li>${esc(t)}</li>`).join("");
  }

  /* ---------------------------------------------------------------- 资金图谱 */
  async function loadGraph() {
    const d = await api("/api/graph");
    state.graph = d;
    $("#graphStats").textContent = `全量 ${d.stats.accounts} 个账户 / ${d.stats.edges} 条边 · 聚焦 ${d.stats.suspicious} 个可疑账户及其一跳关系`;
    renderGangs(d.groups);
    renderSuspects(d.suspicious);
    initForceGraph(d);
  }

  function renderGangs(groups) {
    $("#gangList").innerHTML =
      groups
        .map(
          (g) => `<div class="gang-card">
            <div class="row1"><b>${esc(g.code)} · ${esc(g.level)}团伙</b><span class="mono">${fmtMoney(g.in_amount)}</span></div>
            <div class="row2">${g.members.length} 个节点 · ${esc((g.reasons || []).slice(0, 2).join("；"))}</div>
            <div class="gang-members">${g.members
              .slice(0, 6)
              .map((m) => `<span>${esc(m.name)} ${(m.risk * 100).toFixed(0)}</span>`)
              .join("")}</div>
          </div>`
        )
        .join("") || '<div class="small muted">窗口内未发现团伙</div>';
  }

  function renderSuspects(list) {
    $("#suspectTable").innerHTML = `<thead><tr><th>账户</th><th style="text-align:right">汇入</th><th style="text-align:right">穿透率</th><th style="text-align:right">风险</th></tr></thead>
      <tbody>${list
        .slice(0, 14)
        .map(
          (n) => `<tr class="clickable" data-id="${n.id}">
            <td>${esc(n.name)}<div class="small muted">${n.in_degree} 进 / ${n.out_degree} 出</div></td>
            <td class="num">${fmtMoney(n.in_amount)}</td>
            <td class="num">${(n.pass_through * 100).toFixed(0)}%</td>
            <td class="num" style="color:${n.risk >= 0.6 ? "#ff8d9b" : "#e9c46a"}">${(n.risk * 100).toFixed(0)}</td>
          </tr>`
        )
        .join("")}</tbody>`;
    $$("#suspectTable tr.clickable").forEach((tr) =>
      tr.addEventListener("click", () => showAccount(tr.dataset.id))
    );
  }

  function showAccount(id) {
    const n = state.graph.nodes.find((x) => x.id === id);
    if (!n) return;
    $("#drawerTitle").textContent = n.name;
    $("#drawerSub").textContent = `${n.type === "merchant" ? "商户账户" : "个人账户"} · ${n.id}`;
    $("#drawerBody").innerHTML = `
      <div class="between" style="margin-bottom:14px">
        <div><div style="font-size:30px;font-weight:700;color:${n.risk >= 0.6 ? "#ff6b6b" : "#e9c46a"}">${(n.risk * 100).toFixed(0)}<span class="small muted"> / 100</span></div>
        <div class="small muted">结构性风险分</div></div>
        <span class="badge ${n.risk >= 0.6 ? "b-MANUAL" : "b-WARN"}"><i></i>${n.risk >= 0.6 ? "高危" : "关注"}</span>
      </div>
      <dl class="kv">
        <dt>入账账户数</dt><dd>${n.in_degree} 个不同来源</dd>
        <dt>出账账户数</dt><dd>${n.out_degree} 个</dd>
        <dt>流入金额</dt><dd>${fmtMoney(n.in_amount)} 元</dd>
        <dt>流出金额</dt><dd>${fmtMoney(n.out_amount)} 元</dd>
        <dt>资金穿透率</dt><dd>${(n.pass_through * 100).toFixed(1)}%（流出 / 流入）</dd>
        <dt>平均停留</dt><dd>${n.hold_hours.toFixed(1)} 小时</dd>
      </dl>
      <div class="hr"></div>
      <div class="small muted" style="margin-bottom:8px">命中结构特征</div>
      <ul class="explain-list">${(n.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("") || "<li>无</li>"}</ul>
    `;
    $("#mask").classList.add("on");
    $("#drawer").classList.add("on");
  }

  /* ---- 资金穿透分层图：受害账户 → 中转 → 归集 → 出境 ---- */
  function initForceGraph(data) {
    const canvas = $("#graphCanvas");
    const wrap = canvas.parentElement;
    const dpr = window.devicePixelRatio || 1;
    const W = wrap.clientWidth;
    const H = wrap.clientHeight;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // 1) 圈定"可疑资金网络"：可疑账户 + 一跳邻居，剔除无关商户
    const suspectIds = new Set(data.nodes.filter((n) => n.risk >= 0.3).map((n) => n.id));
    const keep = new Set(suspectIds);
    data.edges.forEach((e) => {
      if (suspectIds.has(e.source)) keep.add(e.target);
      if (suspectIds.has(e.target)) keep.add(e.source);
    });
    let picked = data.nodes.filter((n) => keep.has(n.id));
    if (picked.length > 110) {
      const rank = new Map(picked.map((n) => [n.id, n.risk * 3 + Math.min(2, Math.log10(1 + n.in_amount) / 3)]));
      picked = picked
        .slice()
        .sort((a, b) => rank.get(b.id) - rank.get(a.id))
        .slice(0, 110);
    }
    const ids = new Set(picked.map((n) => n.id));
    const edges = data.edges.filter((e) => ids.has(e.source) && ids.has(e.target));

    // 2) 计算资金层级：以入度 0 为起点做最长路径松弛（限制 3 层，防环路死循环）
    const inAdj = new Map(picked.map((n) => [n.id, []]));
    edges.forEach((e) => inAdj.get(e.target) && inAdj.get(e.target).push(e.source));
    const depth = new Map(picked.map((n) => [n.id, 0]));
    for (let iter = 0; iter < 5; iter++) {
      picked.forEach((n) => {
        let d = 0;
        (inAdj.get(n.id) || []).forEach((p) => {
          const pd = depth.get(p);
          if (pd != null) d = Math.max(d, pd + 1);
        });
        depth.set(n.id, Math.min(3, d));
      });
    }

    // 3) 同心环布点：外环受害/付款方，内环归集与出境
    const R = Math.min(W, H) / 2 - 44;
    const levelNames = ["受害 / 付款账户", "中转账户（水房）", "归集账户", "出境 / 变现"];
    const byLevel = [[], [], [], []];
    picked.forEach((n) => byLevel[depth.get(n.id)].push(n));
    byLevel.forEach((arr) => arr.sort((a, b) => b.in_amount - a.in_amount));

    const positions = new Map();
    byLevel.forEach((arr, lv) => {
      const rad = R * (1 - lv * 0.245);
      const count = arr.length || 1;
      arr.forEach((n, i) => {
        const jitter = ((n.id.charCodeAt(n.id.length - 1) % 17) / 17 - 0.5) * 0.42;
        const ang = (i / count) * Math.PI * 2 + jitter + lv * 0.35;
        positions.set(n.id, { x: W / 2 + Math.cos(ang) * rad, y: H / 2 + Math.sin(ang) * rad });
      });
    });

    const nodes = picked.map((n) => ({
      ...n,
      x: positions.get(n.id).x,
      y: positions.get(n.id).y,
      lv: depth.get(n.id),
      r: 3 + Math.min(6, Math.sqrt(n.in_degree || 0) * 1.6),
    }));
    const index = new Map(nodes.map((n, i) => [n.id, i]));

    let view = { x: 0, y: 0, k: 1 };
    let hover = null;
    let dragging = false;
    let last = null;

    const colorOf = (n) => {
      if (n.risk >= 0.8) return "#e0142c";
      if (n.risk >= 0.6) return "#ff6b6b";
      if (n.risk >= 0.3) return "#e9c46a";
      return "#2fd180";
    };

    const draw = () => {
      ctx.clearRect(0, 0, W, H);
      ctx.save();
      ctx.translate(view.x, view.y);
      ctx.scale(view.k, view.k);

      // 层级参考环
      ctx.setLineDash([2, 6]);
      ctx.strokeStyle = "rgba(120,150,190,0.16)";
      ctx.lineWidth = 1;
      for (let lv = 0; lv < 4; lv++) {
        ctx.beginPath();
        ctx.arc(W / 2, H / 2, R * (1 - lv * 0.245), 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.font = "10px system-ui, sans-serif";
      ctx.fillStyle = "rgba(126,139,161,0.75)";
      ctx.textAlign = "left";
      for (let lv = 0; lv < 4; lv++) {
        const rr = R * (1 - lv * 0.245);
        ctx.fillText(levelNames[lv], W / 2 - rr + 6, H / 2 - rr + 14);
      }

      // 资金边
      edges.forEach((e) => {
        const a = nodes[index.get(e.source)];
        const b = nodes[index.get(e.target)];
        if (!a || !b) return;
        const risky = (a.risk >= 0.3 ? 1 : 0) + (b.risk >= 0.3 ? 1 : 0);
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.strokeStyle =
          risky >= 1
            ? `rgba(224,20,44,${0.14 + Math.min(0.45, e.amount / 90000)})`
            : `rgba(120,150,190,${0.05 + Math.min(0.16, e.amount / 200000)})`;
        ctx.lineWidth = Math.max(0.5, Math.min(2.4, e.amount / 26000));
        if (risky === 2) ctx.setLineDash([4, 4]);
        ctx.stroke();
        ctx.setLineDash([]);
      });

      // 节点
      nodes.forEach((n) => {
        const c = colorOf(n);
        const grd = ctx.createRadialGradient(n.x, n.y, 0, n.x, n.y, n.r * 2.8);
        grd.addColorStop(0, hexA(c, 0.5));
        grd.addColorStop(1, hexA(c, 0));
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r * 2.8, 0, Math.PI * 2);
        ctx.fillStyle = grd;
        ctx.fill();
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fillStyle = c;
        ctx.fill();
        if (n.risk >= 0.3) {
          ctx.strokeStyle = "rgba(255,255,255,0.75)";
          ctx.lineWidth = 0.9;
          ctx.stroke();
        }
      });

      ctx.textAlign = "center";
      nodes
        .filter((n) => n.risk >= 0.3 && n.y < H - 40)
        .forEach((n) => {
          ctx.font = "10px system-ui, sans-serif";
          ctx.fillStyle = "rgba(233,239,249,0.85)";
          ctx.fillText(n.name.length > 7 ? n.name.slice(0, 7) : n.name, n.x, n.y - n.r - 5);
        });

      if (hover) {
        ctx.beginPath();
        ctx.arc(hover.x, hover.y, hover.r + 5, 0, Math.PI * 2);
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 1.4;
        ctx.stroke();
      }
      ctx.restore();
    };

    const hit = (mx, my) => {
      for (let i = nodes.length - 1; i >= 0; i--) {
        const n = nodes[i];
        const sx = n.x * view.k + view.x;
        const sy = n.y * view.k + view.y;
        if ((mx - sx) ** 2 + (my - sy) ** 2 < (n.r * view.k + 7) ** 2) return n;
      }
      return null;
    };

    canvas.onmousemove = (e) => {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      if (dragging && last) {
        view.x += mx - last.x;
        view.y += my - last.y;
        last = { x: mx, y: my };
        draw();
        return;
      }
      const n = hit(mx, my);
      hover = n;
      const tip = $("#graphTip");
      if (n) {
        tip.style.display = "block";
        tip.style.left = Math.min(W - 246, mx + 14) + "px";
        tip.style.top = Math.min(H - 130, my + 14) + "px";
        tip.innerHTML = `<b style="color:#fff">${esc(n.name)}</b><br/>
          <span class="muted">${n.type === "merchant" ? "商户" : "个人"} · 结构性风险 ${(n.risk * 100).toFixed(0)} · 第 ${n.lv} 层</span><br/>
          汇入 ${n.in_degree} 户 · 流出 ${n.out_degree} 户<br/>
          流入 ${fmtMoney(n.in_amount)} · 穿透 ${(n.pass_through * 100).toFixed(0)}%`;
      } else {
        tip.style.display = "none";
      }
      draw();
    };
    canvas.onmouseleave = () => {
      hover = null;
      $("#graphTip").style.display = "none";
      draw();
    };
    canvas.onmousedown = (e) => {
      dragging = true;
      const r = canvas.getBoundingClientRect();
      last = { x: e.clientX - r.left, y: e.clientY - r.top };
      canvas.classList.add("dragging");
    };
    window.addEventListener("mouseup", () => {
      dragging = false;
      canvas.classList.remove("dragging");
      last = null;
    });
    canvas.onwheel = (e) => {
      e.preventDefault();
      const r = canvas.getBoundingClientRect();
      const mx = e.clientX - r.left;
      const my = e.clientY - r.top;
      const k = Math.max(0.5, Math.min(2.8, view.k * (e.deltaY < 0 ? 1.12 : 0.9)));
      view.x = mx - ((mx - view.x) / view.k) * k;
      view.y = my - ((my - view.y) / view.k) * k;
      view.k = k;
      draw();
    };
    canvas.onclick = (e) => {
      const r = canvas.getBoundingClientRect();
      const n = hit(e.clientX - r.left, e.clientY - r.top);
      if (n) showAccount(n.id);
    };
    draw();
  }

  /* ---------------------------------------------------------------- 案例 */
  async function loadCases(q) {
    const d = await api(`/api/cases?q=${encodeURIComponent(q || "")}`);
    $("#caseGrid").innerHTML = d.items
      .map(
        (c) => `<article class="case-card">
          <h3>${esc(c.title)}</h3>
          <div class="tagline"><span class="tag">${esc(c.category)}</span>
            ${c.similarity != null ? `<span>相似度 ${(c.similarity * 100).toFixed(0)}%</span>` : ""}
            <span>· 损失 ${esc(c.loss_range)}</span></div>
          <p>${esc(c.scene)}</p>
          <div class="quote">常见话术：${esc(c.script)}</div>
          <div class="meta-line">识别信号：${esc(c.signals)}</div>
          <div class="advice">处置建议：${esc(c.advice)}</div>
        </article>`
      )
      .join("") || '<div class="small muted">没有匹配案例，换个关键词试试</div>';
  }

  function initCases() {
    const chips = ["刷单", "游戏装备", "屏幕共享", "跑分", "注销校园贷", "AI 换脸", "境外高薪", "尾款"];
    $("#caseChips").innerHTML = chips.map((c) => `<button class="chip" data-q="${c}">${c}</button>`).join("");
    $("#caseChips").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      $("#caseSearch").value = b.dataset.q;
      loadCases(b.dataset.q);
    });
    $("#btnCaseSearch").addEventListener("click", () => loadCases($("#caseSearch").value));
    $("#caseSearch").addEventListener("keydown", (e) => { if (e.key === "Enter") loadCases($("#caseSearch").value); });
  }

  /* ---------------------------------------------------------------- 模型治理 */
  async function loadModel() {
    const d = await api("/api/model/metrics");
    state.model = d;
    renderPR(d);
    renderMatrix(d);
    renderWeights(d.features);
    renderSliders(d.settings);
    $("#mPrec").textContent = pct(d.current.precision);
    $("#mRec").textContent = pct(d.current.recall);
    $("#mFpr").textContent = pct(d.current.fpr, 2);
  }

  function renderPR(d) {
    QSChart.prCurve($("#prChart"), { sweep: d.sweep, marker: d.settings.threshold_warn });
    const host = $("#prChart").parentElement;
    if (!host.querySelector(".sample-note")) {
      const p = document.createElement("p");
      p.className = "small muted sample-note";
      p.style.margin = "8px 0 0";
      p.textContent = `样本：${d.samples} 笔（含 ${d.labels.fraud || 0} 笔确认为诈骗、${d.labels.hard_negative || 0} 笔"大额但正常"的硬负样本）`;
      host.appendChild(p);
    }
  }

  function renderMatrix(d) {
    const c = d.current;
    $("#matrix").innerHTML = `
      <div class="hd"></div><div class="hd" style="text-align:center">模型判定：预警</div><div class="hd" style="text-align:center">模型判定：放行</div>
      <div class="hd">真实：诈骗</div>
      <div class="cell good"><b>${c.tp}</b><small>命中（TP）</small></div>
      <div class="cell bad"><b>${c.fn}</b><small>漏放（FN）</small></div>
      <div class="hd">真实：正常</div>
      <div class="cell bad"><b>${c.fp}</b><small>误报（FP）</small></div>
      <div class="cell good"><b>${c.tn}</b><small>正确放行（TN）</small></div>`;
  }

  function renderWeights(features) {
    $("#weightList").innerHTML = features
      .slice()
      .sort((a, b) => b.weight - a.weight)
      .map(
        (f) => `<div class="weight-row" title="${esc(f.desc)}">
          <span class="nm">${esc(f.name)}</span>
          <span class="track" style="height:6px"><i style="width:${(f.weight / 0.14) * 100}%;background:linear-gradient(90deg,#4b8ef7,#8ab6ff)"></i></span>
          <span class="wt">${f.weight.toFixed(2)}</span>
        </div>`
      )
      .join("");
  }

  function renderSliders(settings) {
    const defs = [
      { key: "threshold_warn", label: "关注 · 弹窗提醒", color: "#e9c46a" },
      { key: "threshold_stepup", label: "强验证 · 人脸 + 口令", color: "#f4a261" },
      { key: "threshold_manual", label: "人工复核 · 电话核实", color: "#ff6b6b" },
      { key: "threshold_block", label: "拦截 · 直接阻断", color: "#e0142c" },
    ];
    $("#sliders").innerHTML = defs
      .map(
        (d) => `<div class="slider-row">
          <div class="head"><span><i style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${d.color};margin-right:6px"></i>${d.label}</span><b id="val-${d.key}">${Math.round(settings[d.key])}</b></div>
          <input type="range" min="10" max="96" step="1" value="${Math.round(settings[d.key])}" data-key="${d.key}" style="--c:${d.color}" />
        </div>`
      )
      .join("");

    let timer = null;
    $$("#sliders input[type=range]").forEach((inp) =>
      inp.addEventListener("input", () => {
        $("#val-" + inp.dataset.key).textContent = inp.value;
        clearTimeout(timer);
        timer = setTimeout(applyThresholds, 180);
      })
    );
  }

  async function applyThresholds() {
    const body = {};
    $$("#sliders input[type=range]").forEach((i) => (body[i.dataset.key] = Number(i.value)));
    try {
      const settings = await post("/api/model/settings", body);
      const d = await api("/api/model/metrics");
      state.model = d;
      renderPR(d);
      renderMatrix(d);
      $("#mPrec").textContent = pct(d.current.precision);
      $("#mRec").textContent = pct(d.current.recall);
      $("#mFpr").textContent = pct(d.current.fpr, 2);
      renderSliders(settings);
      await loadOverview();
      toast("阈值已生效，驾驶舱统计同步刷新");
    } catch (err) {
      toast("阈值非法：" + err.message);
    }
  }

  /* ---------------------------------------------------------------- 启动 */
  async function boot() {
    initTabs();
    initScore();
    initCases();
    $("#mask").addEventListener("click", closeDrawer);
    $("#drawerClose").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

    try {
      state.meta = await api("/api/meta");
      await loadOverview();
      state.loaded.dash = true;
      const hash = (location.hash || "").replace("#", "");
      if (hash && hash !== "dash") activate(hash);
      if (new URLSearchParams(location.search).get("auto") === "1") {
        activate("score");
        setTimeout(doScore, 300);
      }
    } catch (err) {
      toast("数据加载失败，请确认后端已启动");
      console.error(err);
    }
  }

  window.addEventListener("resize", () => {
    if (state.overview) {
      renderTrend(state.overview.trend);
      renderLevels(state.overview.distribution);
    }
  });

  boot();
})();
