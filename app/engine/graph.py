"""
青盾 QingShield —— 资金网络图谱分析

做三件事：
1. 把交易流水还原成"账户—账户"的有向资金图；
2. 用度分布 + 资金穿透率 + 停留时长识别水房/跑分/归集/环路等典型洗钱结构；
3. 用标签传播（Label Propagation）做社区划分，把散点账户聚成"团伙"。

不依赖 networkx，全部指标自实现，保证零重依赖即可复现。
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta

from .. import db

_CACHE: dict = {"at": 0.0, "hours": 0, "payload": None}


def _parse(ts: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(ts[:19], fmt)
        except ValueError:
            continue
    return datetime.now()


def _node_names(conn) -> dict[str, dict]:
    """账户号 → 名称/类型 映射，用于图节点展示。"""
    names: dict[str, dict] = {}
    for r in conn.execute("SELECT account_no, name, segment, city FROM users").fetchall():
        names[r["account_no"]] = {
            "name": r["name"],
            "type": "customer",
            "segment": r["segment"],
            "city": r["city"],
        }
    for r in conn.execute("SELECT account_no, name, category, bank, blacklist FROM payees").fetchall():
        names[r["account_no"]] = {
            "name": r["name"],
            "type": "merchant" if r["category"] == "商户" else "payee",
            "bank": r["bank"],
            "blacklist": bool(r["blacklist"]),
        }
    return names


def _label_propagation(nodes: list[str], adj: dict[str, set[str]], rounds: int = 12) -> dict[str, int]:
    """同步式标签传播，按节点度降序更新，结果稳定可复现。"""
    labels = {n: i for i, n in enumerate(sorted(nodes))}
    order = sorted(nodes, key=lambda n: (-len(adj[n]), n))
    for _ in range(rounds):
        changed = 0
        for n in order:
            if not adj[n]:
                continue
            counter: dict[int, int] = defaultdict(int)
            for nb in adj[n]:
                counter[labels[nb]] += 1
            best = max(counter.items(), key=lambda kv: (kv[1], -kv[0]))[0]
            if labels[n] != best:
                labels[n] = best
                changed += 1
        if changed == 0:
            break
    # 归一化为连续编号
    remap = {old: i for i, old in enumerate(sorted(set(labels.values())))}
    return {n: remap[l] for n, l in labels.items()}


def _find_cycles(edges: list[tuple[str, str]], limit: int = 40) -> list[list[str]]:
    """在强连通近似上找 2-3 元环路（对刷、环形走账）。"""
    adj: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        adj[a].add(b)
    cycles: list[list[str]] = []
    seen: set[frozenset] = set()
    for a, b in edges:
        if a in adj.get(b, ()) and a != b:
            key = frozenset((a, b))
            if key not in seen:
                seen.add(key)
                cycles.append([a, b])
        for c in adj.get(b, ()):
            if a in adj.get(c, ()) and len({a, b, c}) == 3:
                key = frozenset((a, b, c))
                if key not in seen:
                    seen.add(key)
                    cycles.append([a, b, c])
        if len(cycles) >= limit:
            break
    return cycles


def analyze(hours: int | None = None, force: bool = False) -> dict:
    """计算窗口内资金网络的结构性指标，带 30 秒缓存。"""
    if hours is None:
        hours = int(db.get_settings().get("graph_window_hours", 72))
    now = time.time()
    if (
        not force
        and _CACHE["payload"] is not None
        and _CACHE["hours"] == hours
        and now - _CACHE["at"] < 30
    ):
        return _CACHE["payload"]

    since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    with db.session() as conn:
        rows = conn.execute(
            "SELECT from_account, to_account, amount, ts FROM transactions "
            "WHERE ts >= ? AND from_account != '' AND to_account != ''",
            (since,),
        ).fetchall()
        names = _node_names(conn)
        black = {
            r["account_no"]
            for r in conn.execute("SELECT account_no FROM payees WHERE blacklist = 1").fetchall()
        }

    edge_agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"count": 0, "amount": 0.0, "first": None, "last": None})
    stats: dict[str, dict] = {}

    def _st(acc: str) -> dict:
        if acc not in stats:
            stats[acc] = {
                "in_senders": set(),
                "out_receivers": set(),
                "in_amount": 0.0,
                "out_amount": 0.0,
                "in_count": 0,
                "out_count": 0,
                "first_in": None,
                "last_out": None,
            }
        return stats[acc]

    for r in rows:
        a, b, amt, ts = r["from_account"], r["to_account"], float(r["amount"]), r["ts"]
        if not a or not b or a == b:
            continue
        agg = edge_agg[(a, b)]
        agg["count"] += 1
        agg["amount"] += amt
        agg["first"] = agg["first"] or ts
        agg["last"] = ts

        sa, sb = _st(a), _st(b)
        sa["out_receivers"].add(b)
        sa["out_amount"] += amt
        sa["out_count"] += 1
        sa["last_out"] = max(sa["last_out"] or ts, ts)
        sb["in_senders"].add(a)
        sb["in_amount"] += amt
        sb["in_count"] += 1
        sb["first_in"] = min(sb["first_in"] or ts, ts)

    adj: dict[str, set[str]] = defaultdict(set)
    for (a, b) in edge_agg:
        adj[a].add(b)
        adj[b].add(a)

    nodes = sorted(stats.keys())
    community = _label_propagation(nodes, adj)

    node_payload: list[dict] = []
    for acc in nodes:
        s = stats[acc]
        in_amt, out_amt = s["in_amount"], s["out_amount"]
        pass_through = (out_amt / in_amt) if in_amt > 0 else 0.0
        hold_hours = 24.0
        if s["first_in"] and s["last_out"]:
            hold_hours = max(0.0, (_parse(s["last_out"]) - _parse(s["first_in"])).total_seconds() / 3600)

        # 结构性风险 0..1 —— 每一项都可单独向评委解释
        meta = names.get(acc, {"name": acc[-6:], "type": "unknown"})
        is_merchant = meta.get("type") == "merchant"
        risk = 0.0
        reasons: list[str] = []
        indeg, outdeg = len(s["in_senders"]), len(s["out_receivers"])
        if acc in black:
            risk += 0.32
            reasons.append("命中涉诈黑名单")
        # 商户天然"多进少出"，只看结构会误判，故商户不计入结构风险
        if not is_merchant:
            if indeg >= 3:
                risk += min(0.22, 0.045 * indeg)
                reasons.append(f"{indeg} 个不同账户汇入")
            if pass_through >= 0.7 and in_amt > 3000:
                risk += 0.20
                reasons.append(f"资金穿透率 {pass_through:.0%}")
            if outdeg <= 2 and indeg >= 3 and pass_through >= 0.5:
                risk += 0.13
                reasons.append("多进少出，典型水房结构")
            if hold_hours <= 6 and in_amt > 3000:
                risk += 0.10
                reasons.append(f"资金停留仅 {hold_hours:.1f} 小时")
            if outdeg >= 3 and indeg >= 3:
                risk += 0.05
                reasons.append("多进多出，疑似中转")
            if in_amt > 100000:
                risk += 0.04
                reasons.append("窗口内流入超 10 万元")
        risk = round(min(1.0, risk), 3)
        node_payload.append(
            {
                "id": acc,
                "name": meta.get("name", acc[-6:]),
                "type": meta.get("type", "unknown"),
                "segment": meta.get("segment", ""),
                "city": meta.get("city", ""),
                "in_degree": indeg,
                "out_degree": outdeg,
                "in_amount": round(in_amt, 2),
                "out_amount": round(out_amt, 2),
                "pass_through": round(min(1.0, pass_through), 3),
                "hold_hours": round(hold_hours, 2),
                "risk": risk,
                "community": community[acc],
                "reasons": reasons,
            }
        )

    edges = [
        {
            "source": a,
            "target": b,
            "count": v["count"],
            "amount": round(v["amount"], 2),
        }
        for (a, b), v in edge_agg.items()
    ]
    cycles = _find_cycles(list(edge_agg.keys()))

    # 可疑账户与团伙聚合：可疑节点之间的连通分量即一个"团伙"
    suspicious = [n for n in node_payload if n["risk"] >= 0.30]
    suspicious.sort(key=lambda n: (-n["risk"], -n["in_amount"]))
    sus_ids = {n["id"] for n in suspicious}
    sus_adj: dict[str, set[str]] = defaultdict(set)
    for (a, b) in edge_agg:
        if a in sus_ids and b in sus_ids:
            sus_adj[a].add(b)
            sus_adj[b].add(a)

    seen: set[str] = set()
    components: list[list[str]] = []
    for sid in [n["id"] for n in suspicious]:
        if sid in seen:
            continue
        queue, comp = deque([sid]), []
        seen.add(sid)
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            for nb in sus_adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    queue.append(nb)
        components.append(comp)

    by_id = {n["id"]: n for n in suspicious}
    group_list = []
    for comp in components:
        members = [by_id[m] for m in comp]
        reasons = sorted({r for m in members for r in m["reasons"]})
        group_list.append(
            {
                "community": members[0]["community"],
                "members": [
                    {"id": m["id"], "name": m["name"], "risk": m["risk"], "type": m["type"]}
                    for m in sorted(members, key=lambda x: -x["risk"])[:12]
                ],
                "in_amount": round(sum(m["in_amount"] for m in members), 2),
                "risk": max(m["risk"] for m in members),
                "reasons": reasons[:5],
            }
        )
    group_list.sort(key=lambda g: -g["in_amount"])
    for i, g in enumerate(group_list[:8], start=1):
        g["code"] = f"QS-G{i:02d}"
        g["level"] = "高危" if g["risk"] >= 0.7 else "关注"
    group_list = group_list[:8]

    payload = {
        "window_hours": hours,
        "nodes": node_payload,
        "edges": edges,
        "cycles": cycles[:12],
        "suspicious": suspicious[:40],
        "groups": group_list,
        "stats": {
            "accounts": len(node_payload),
            "edges": len(edges),
            "suspicious": len(suspicious),
            "max_in_amount": max([n["in_amount"] for n in node_payload], default=0),
        },
    }
    _CACHE.update({"at": now, "hours": hours, "payload": payload})
    return payload


def payee_structural_risk(payee_account: str) -> tuple[float, str]:
    """供实时评分调用：取对手方在图中的结构性风险。"""
    try:
        data = analyze()
    except Exception:
        return 0.0, ""
    for n in data["nodes"]:
        if n["id"] == payee_account:
            detail = "；".join(n["reasons"][:2])
            return float(n["risk"]), detail
    return 0.0, ""


def invalidate() -> None:
    _CACHE["payload"] = None
