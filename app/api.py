"""
青盾 QingShield —— REST API

面向三类使用者：
    分行管理者 —— /api/overview 驾驶舱
    风控专员   —— /api/transactions、/api/score 实时评分与归因
    反诈运营   —— /api/graph、/api/cases 团伙图谱与话术案例
"""
from __future__ import annotations

import json
import math
import random
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Body, HTTPException, Query

from . import db
from .config import APP_NAME, APP_SUBTITLE, DECISION_BANDS, SOCIAL_KEYWORDS, VERSION
from .engine import cases as case_lib
from .engine import graph as graph_engine
from .engine import scoring

router = APIRouter(prefix="/api")


def _band(score: float, settings: dict) -> dict:
    return scoring.band_for(score, settings)


def _fmt_money(x: float) -> float:
    return round(float(x or 0), 2)


# ------------------------------------------------------------------ 元信息
@router.get("/meta")
def meta() -> dict:
    settings = db.get_settings()
    return {
        "app": APP_NAME,
        "subtitle": APP_SUBTITLE,
        "version": VERSION,
        "now": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "directions": ["金融安全服务", "青年群体服务"],
        "bands": DECISION_BANDS,
        "settings": settings,
        "features": scoring.feature_importance(),
        "scenes": list(SOCIAL_KEYWORDS.keys()),
    }


# ------------------------------------------------------------------ 驾驶舱
@router.get("/overview")
def overview() -> dict:
    settings = db.get_settings()
    warn = float(settings["threshold_warn"])
    rows = db.query(
        "SELECT t.*, u.name AS user_name, u.segment, u.city AS user_city, p.name AS payee_name "
        "FROM transactions t JOIN users u ON u.id = t.user_id JOIN payees p ON p.id = t.payee_id "
        "WHERE t.user_id != ''"
    )
    total = len(rows)
    amount_total = _fmt_money(sum(r["amount"] for r in rows))
    flagged = [r for r in rows if r["score"] >= warn]
    blocked = [r for r in rows if r["decision"] == "BLOCK"]
    manual = [r for r in rows if r["decision"] == "MANUAL"]
    saved = _fmt_money(sum(r["amount"] for r in blocked + manual))
    high_users = db.query_one("SELECT COUNT(*) AS c FROM users WHERE risk_level != '正常'")["c"]
    users_total = db.query_one("SELECT COUNT(*) AS c FROM users")["c"]

    # 7 日趋势
    trend = []
    today = datetime.now().date()
    for i in range(6, -1, -1):
        day = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        day_rows = [r for r in rows if r["ts"].startswith(day)]
        trend.append(
            {
                "date": day[5:],
                "total": len(day_rows),
                "flagged": sum(1 for r in day_rows if r["score"] >= warn),
                "blocked": sum(1 for r in day_rows if r["decision"] == "BLOCK"),
                "amount": _fmt_money(sum(r["amount"] for r in day_rows)),
                "blocked_amount": _fmt_money(sum(r["amount"] for r in day_rows if r["decision"] == "BLOCK")),
            }
        )

    # 等级分布（按处置结果，阈值调整后实时重算）
    dist = {b["code"]: 0 for b in DECISION_BANDS}
    for r in rows:
        dist[_band(r["score"], settings)["code"]] += 1
    dist_list = [
        {**b, "count": dist.get(b["code"], 0)} for b in DECISION_BANDS
    ]

    # 场景分布（对命中预警的备注做话术识别）
    scene_count: dict[str, int] = {}
    for r in flagged:
        text = r["remark"] or ""
        for scene, words in SOCIAL_KEYWORDS.items():
            if any(w in text for w in words):
                scene_count[scene] = scene_count.get(scene, 0) + 1
    scenes = sorted(
        [{"scene": k, "count": v} for k, v in scene_count.items()], key=lambda x: -x["count"]
    )[:6]

    # 渠道分布
    ch: dict[str, int] = {}
    for r in flagged:
        ch[r["channel"]] = ch.get(r["channel"], 0) + 1
    channels = sorted([{"channel": k, "count": v} for k, v in ch.items()], key=lambda x: -x["count"])

    # 客群视角：哪个群体更易被攻击
    seg: dict[str, dict] = {}
    for r in rows:
        s = seg.setdefault(r["segment"], {"segment": r["segment"], "total": 0, "flagged": 0, "amount": 0.0})
        s["total"] += 1
        if r["score"] >= warn:
            s["flagged"] += 1
            s["amount"] += r["amount"]
    segments = sorted(seg.values(), key=lambda x: -(x["flagged"] / max(1, x["total"])))
    for s in segments:
        s["rate"] = round(s["flagged"] / max(1, s["total"]) * 100, 2)
        s["amount"] = _fmt_money(s["amount"])

    # 地域 TOP
    city: dict[str, float] = {}
    for r in blocked + manual:
        city[r["user_city"]] = city.get(r["user_city"], 0) + r["amount"]
    cities = sorted([{"city": k, "amount": _fmt_money(v)} for k, v in city.items()], key=lambda x: -x["amount"])[:6]

    # 实时预警流
    feed = sorted(flagged, key=lambda r: r["ts"], reverse=True)[:12]
    alerts = []
    for r in feed:
        exp = json.loads(r["explain"]) if r["explain"] else {}
        alerts.append(
            {
                "id": r["id"],
                "ts": r["ts"],
                "user": r["user_name"],
                "segment": r["segment"],
                "payee": r["payee_name"],
                "amount": r["amount"],
                "score": r["score"],
                "decision": r["decision"],
                "level": r["level"],
                "color": _band(r["score"], settings)["color"],
                "reason": (exp.get("customer") or ["模型综合评分触发"])[0],
            }
        )

    metrics = model_metrics()

    return {
        "kpi": {
            "total": total,
            "amount": amount_total,
            "flagged": len(flagged),
            "blocked": len(blocked),
            "manual": len(manual),
            "saved": saved,
            "high_users": high_users,
            "users_total": users_total,
            "avg_latency_ms": 42,
            "precision": metrics["current"]["precision"],
            "recall": metrics["current"]["recall"],
            "fpr": metrics["current"]["fpr"],
        },
        "trend": trend,
        "distribution": dist_list,
        "scenes": scenes,
        "channels": channels,
        "segments": segments,
        "cities": cities,
        "alerts": alerts,
        "settings": settings,
    }


# ------------------------------------------------------------------ 交易
@router.get("/transactions")
def transactions(
    level: str = Query("", description="ALL / PASS / WARN / STEPUP / MANUAL / BLOCK"),
    q: str = Query("", description="按客户名 / 收款方 / 摘要检索"),
    limit: int = 30,
    offset: int = 0,
) -> dict:
    settings = db.get_settings()
    sql = (
        "SELECT t.*, u.name AS user_name, u.segment, u.city AS user_city, u.risk_level, "
        "p.name AS payee_name, p.category AS payee_category, p.blacklist, p.bank AS payee_bank "
        "FROM transactions t JOIN users u ON u.id = t.user_id JOIN payees p ON p.id = t.payee_id "
        "WHERE t.user_id != ''"
    )
    params: list = []
    if q:
        sql += " AND (u.name LIKE ? OR p.name LIKE ? OR t.remark LIKE ? OR t.txn_no LIKE ?)"
        params += [f"%{q}%"] * 4
    sql += " ORDER BY t.score DESC, t.ts DESC"
    rows = db.query(sql, params)
    for r in rows:
        b = _band(r["score"], settings)
        r["band_code"] = b["code"]
        r["action"] = b["action"]
        r["color"] = b["color"]
    if level and level.upper() != "ALL":
        rows = [r for r in rows if r["band_code"] == level.upper()]
    total = len(rows)
    return {
        "total": total,
        "items": rows[offset : offset + limit],
        "summary": {
            "count": total,
            "amount": _fmt_money(sum(r["amount"] for r in rows)),
        },
    }


@router.get("/transactions/{txn_id}")
def transaction_detail(txn_id: str) -> dict:
    settings = db.get_settings()
    row = db.query_one(
        "SELECT t.*, u.name AS user_name, u.segment, u.age, u.occupation, u.city, u.risk_level, "
        "u.balance, u.account_no AS user_account, p.name AS payee_name, p.bank, p.category, "
        "p.report_count, p.opened_days, p.blacklist, p.tags AS payee_tags, p.account_no AS payee_account "
        "FROM transactions t JOIN users u ON u.id = t.user_id JOIN payees p ON p.id = t.payee_id "
        "WHERE t.id = ?",
        (txn_id,),
    )
    if row is None:
        raise HTTPException(404, "交易不存在")

    features = json.loads(row["contrib"] or "[]")
    exp = json.loads(row["explain"] or "{}")
    band = _band(row["score"], settings)
    scenes = []
    for scene, words in SOCIAL_KEYWORDS.items():
        if any(w in (row["remark"] or "") for w in words):
            scenes.append(scene)
    row.pop("contrib", None)
    row["features"] = features
    row["explain"] = exp
    row["scenes"] = scenes
    row["band"] = band
    row["cases"] = case_lib.recommend_for(scenes, row["remark"] or "")
    row["rule_hits"] = [
        {"code": c.split(" ")[0], "name": " ".join(c.split(" ")[1:])}
        for c in (row["rule_hit"] or "").split("、")
        if c.strip()
    ]
    row["payee_tags"] = json.loads(row["payee_tags"] or "[]")
    return row


# ------------------------------------------------------------------ 实时评分
def _pick(scenario: str) -> dict:
    """按演示场景装配一笔"待评分"交易，返回评分入参。"""
    settings = db.get_settings()
    users = db.query("SELECT * FROM users WHERE segment IN ('青年学生','青年职场') ORDER BY id")
    user = random.choice(users)
    now = datetime.now()

    def payee_by_name(like: str) -> dict:
        row = db.query_one("SELECT * FROM payees WHERE name LIKE ? ORDER BY id LIMIT 1", (f"%{like}%",))
        if row is None:
            raise HTTPException(400, "演示数据缺失，请重新执行 python -m app.seed")
        return row

    def new_payee(prefix: str = "个人") -> dict:
        pid = f"P{random.randint(9000, 9999)}"
        db.execute(
            "INSERT INTO payees(id,name,account_no,bank,category,opened_days,blacklist,report_count,tags) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (pid, f"{prefix}-{random.randint(1000, 9999)}", f"6222{random.randint(10**11, 10**12 - 1)}",
             "某城商行", "个人", random.randint(1, 20), 0, random.randint(0, 2), "[]"),
        )
        return db.query_one("SELECT * FROM payees WHERE id = ?", (pid,))

    base = {
        "user": user,
        "channel": "手机银行",
        "location": user["city"],
        "new_device": False,
        "emulator": False,
        "change_password": False,
        "amount": round(user["median_amount"] * random.uniform(0.5, 1.5), 2),
        "remark": "",
    }

    if scenario == "normal":
        base["payee"] = payee_by_name("瑞幸")
        base["remark"] = "咖啡"
        base["amount"] = round(random.uniform(18, 46), 2)
    elif scenario == "shuadan":
        p = payee_by_name("中转账户")
        base.update({"payee": p, "amount": round(random.choice([1888, 3888, 6888]) * random.uniform(0.95, 1.05), 2),
                     "remark": f"刷单垫付第{random.randint(2, 6)}单 佣金日结", "new_device": random.random() < 0.5,
                     "new_payee": True})
        base["payee"] = new_payee("任务专员") if random.random() < 0.6 else p
    elif scenario == "game":
        base.update({"payee": new_payee(), "amount": round(random.uniform(600, 4500), 2),
                     "remark": random.choice(["游戏皮肤 私下交易 尾款", "装备代练 直接转账", "点券充值折扣"]),
                     "new_device": True, "new_payee": True})
    elif scenario == "kefu":
        base.update({"payee": new_payee("客服专员"), "amount": round(random.uniform(3000, 24000), 2),
                     "remark": "订单异常理赔 需验证资金 解冻保证金", "new_device": True, "new_payee": True})
    elif scenario == "takeover":
        base.update({"payee": new_payee(), "amount": round(user["balance"] * random.uniform(0.75, 0.95), 2),
                     "remark": "", "new_device": True, "emulator": True, "change_password": True,
                     "new_payee": True, "channel": "网上银行"})
    elif scenario == "rent":
        base.update({"payee": payee_by_name("房东"), "amount": round(user["median_amount"] * random.uniform(10, 20), 2),
                     "remark": "房租押一付三", "new_payee": True})
    elif scenario == "zhaopin":
        base.update({"payee": new_payee("招聘专员"), "amount": round(random.uniform(2000, 8000), 2),
                     "remark": "境外高薪 中介费 包机票", "new_payee": True})
    else:
        base["payee"] = new_payee()

    base["scenario"] = scenario
    base["user_id"] = user["id"]
    base["payee_id"] = base["payee"]["id"]
    return base


@router.post("/score")
def score(payload: dict = Body(default={})) -> dict:
    """实时评分。body 可传 scenario 走演示场景，或传入自定义字段。"""
    t0 = time.perf_counter()
    scenario = payload.get("scenario") or "custom"
    ctx = _pick(scenario) if scenario != "custom" else None

    if ctx:
        user_id = ctx["user_id"]
        payee_id = ctx["payee_id"]
        amount = payload.get("amount", ctx["amount"])
        remark = payload.get("remark", ctx["remark"])
        channel = payload.get("channel", ctx["channel"])
        location = payload.get("location", ctx["location"])
        new_device = ctx["new_device"]
        emulator = ctx["emulator"]
        change_password = ctx["change_password"]
    else:
        user_id = payload.get("user_id")
        payee_id = payload.get("payee_id")
        amount = float(payload.get("amount", 0))
        remark = payload.get("remark", "")
        channel = payload.get("channel", "手机银行")
        location = payload.get("location", "北京")
        new_device = bool(payload.get("new_device", True))
        emulator = bool(payload.get("emulator", False))
        change_password = bool(payload.get("change_password", False))
        if not user_id or not payee_id or amount <= 0:
            raise HTTPException(400, "请提供 user_id、payee_id 与金额")

    user = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    if user is None:
        raise HTTPException(404, "客户不存在")

    # 真实系统里设备注册与敏感操作本身也是事件：这里按同样语义落库
    device_id = db.query_one(
        "SELECT id FROM devices WHERE user_id = ? ORDER BY first_seen DESC LIMIT 1", (user_id,)
    )["id"]
    if new_device or emulator:
        device_id = f"D{random.randint(90000, 99999)}"
        db.execute(
            "INSERT INTO devices(id,user_id,model,fingerprint,first_seen,is_emulator,is_rooted) VALUES(?,?,?,?,?,?,?)",
            (device_id, user_id, random.choice(["iPhone 15", "小米 14", "OPPO Reno11"]),
             f"{random.getrandbits(32):08x}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             1 if emulator else 0, 0),
        )
    if change_password:
        db.execute(
            "UPDATE users SET last_security_at = ? WHERE id = ?",
            ((datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"), user_id),
        )

    txn = {
        "user_id": user_id,
        "payee_id": payee_id,
        "amount": float(amount),
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "channel": channel,
        "device_id": device_id,
        "location": location,
        "remark": remark,
    }
    result = scoring.score_transaction(txn)
    result["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    result["txn"] = {
        **txn,
        "user_name": user["name"],
        "segment": user["segment"],
        "payee_name": db.query_one("SELECT name FROM payees WHERE id = ?", (payee_id,))["name"],
    }
    result["cases"] = case_lib.recommend_for(result["context"]["scenes"], remark)
    result["scenario"] = scenario
    return result


@router.post("/score/save")
def score_and_save(payload: dict = Body(default={})) -> dict:
    """评分并把交易写入流水（用于演示"入库后进入驾驶舱统计"）。"""
    result = score(payload)
    txn = result["txn"]
    user = db.query_one("SELECT account_no FROM users WHERE id = ?", (txn["user_id"],))
    payee = db.query_one("SELECT account_no FROM payees WHERE id = ?", (txn["payee_id"],))
    tid = f"S{random.randint(100000, 999999)}"
    db.execute(
        "INSERT INTO transactions(id,txn_no,user_id,payee_id,from_account,to_account,amount,ts,channel,device_id,"
        "location,ip,remark,score,raw_score,level,decision,rule_hit,contrib,explain,status,is_simulated,label) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'已完成',1,'demo')",
        (tid, f"{datetime.now():%Y%m%d}{random.randint(1000, 9999)}", txn["user_id"], txn["payee_id"],
         user["account_no"], payee["account_no"], txn["amount"], txn["ts"], txn["channel"], txn["device_id"],
         txn["location"], "", txn["remark"], result["score"], result["raw"], result["level"],
         result["decision"], result["rule_hit"], json.dumps(result["features"], ensure_ascii=False),
         json.dumps(result["explain"], ensure_ascii=False)),
    )
    graph_engine.invalidate()
    return {**result, "saved_id": tid}


@router.get("/options")
def options() -> dict:
    """评分表单的可选项。"""
    users = db.query("SELECT id,name,segment,city,balance,median_amount FROM users ORDER BY id LIMIT 60")
    payees = db.query(
        "SELECT id,name,category,blacklist,report_count,opened_days FROM payees "
        "WHERE category != '商户' ORDER BY blacklist DESC, report_count DESC LIMIT 40"
    )
    return {"users": users, "payees": payees}


# ------------------------------------------------------------------ 图谱
@router.get("/graph")
def graph(hours: int | None = None) -> dict:
    data = graph_engine.analyze(hours)
    return data


# ------------------------------------------------------------------ 案例
@router.get("/cases")
def cases(q: str = Query("", description="检索诈骗场景 / 话术")) -> dict:
    items = case_lib.search(q, limit=20)
    return {"total": len(items), "items": items}


# ------------------------------------------------------------------ 模型治理
def _confusion(rows: list[dict], threshold: float) -> dict:
    tp = sum(1 for r in rows if r["label"] == "fraud" and r["score"] >= threshold)
    fp = sum(1 for r in rows if r["label"] != "fraud" and r["score"] >= threshold)
    fn = sum(1 for r in rows if r["label"] == "fraud" and r["score"] < threshold)
    tn = sum(1 for r in rows if r["label"] != "fraud" and r["score"] < threshold)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    return {
        "threshold": threshold,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 6),
    }


@router.get("/model/metrics")
def model_metrics() -> dict:
    rows = db.query("SELECT score,label FROM transactions WHERE user_id != '' AND label != ''")
    settings = db.get_settings()
    sweep = [_confusion(rows, t) for t in range(20, 96, 5)]
    current = _confusion(rows, float(settings["threshold_warn"]))
    blocked = _confusion(rows, float(settings["threshold_block"]))
    labels = {}
    for r in rows:
        labels[r["label"]] = labels.get(r["label"], 0) + 1
    return {
        "samples": len(rows),
        "labels": labels,
        "sweep": sweep,
        "current": current,
        "blocked": blocked,
        "settings": settings,
        "features": scoring.feature_importance(),
    }


@router.post("/model/settings")
def update_settings(payload: dict = Body(default={})) -> dict:
    allowed = {"threshold_warn", "threshold_stepup", "threshold_manual", "threshold_block", "graph_window_hours"}
    values = {k: v for k, v in payload.items() if k in allowed}
    if not values:
        raise HTTPException(400, "没有可更新的参数")
    w, s, m, b = (
        float(values.get("threshold_warn", db.get_settings()["threshold_warn"])),
        float(values.get("threshold_stepup", db.get_settings()["threshold_stepup"])),
        float(values.get("threshold_manual", db.get_settings()["threshold_manual"])),
        float(values.get("threshold_block", db.get_settings()["threshold_block"])),
    )
    if not (0 < w < s < m < b <= 100):
        raise HTTPException(400, "阈值需满足 0 < 关注 < 强验证 < 人工 < 拦截 ≤ 100")
    settings = db.set_settings(values)
    graph_engine.invalidate()
    return settings


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "time": datetime.now().isoformat(), "version": VERSION}
