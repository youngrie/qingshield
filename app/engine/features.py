"""
青盾 QingShield —— 特征工程

把一笔待评交易与其"个人历史基线 + 对手方画像 + 设备环境 + 语义文本"对齐，
输出 13 个可解释的风险信号（value ∈ [0,1]），不做黑盒嵌入。
所有特征均可单独向客户与风控专员说明，满足《个人信息保护法》最小必要原则。
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from .. import db
from ..config import FEATURE_SPECS, SOCIAL_KEYWORDS

# 主要城市经纬度，用于「不可能旅行」判定
CITY_GEO: dict[str, tuple[float, float]] = {
    "北京": (39.90, 116.40),
    "上海": (31.23, 121.47),
    "广州": (23.13, 113.26),
    "深圳": (22.54, 114.06),
    "杭州": (30.27, 120.16),
    "成都": (30.57, 104.07),
    "武汉": (30.59, 114.31),
    "西安": (34.34, 108.94),
    "南京": (32.06, 118.80),
    "重庆": (29.56, 106.55),
    "长沙": (28.23, 112.94),
    "郑州": (34.75, 113.62),
    "苏州": (31.30, 120.62),
    "青岛": (36.07, 120.38),
    "昆明": (25.04, 102.72),
    "哈尔滨": (45.80, 126.53),
    "乌鲁木齐": (43.83, 87.62),
    "三亚": (18.25, 109.51),
}


def _parse(ts: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(str(ts)[:19], fmt)
        except ValueError:
            continue
    return datetime.now()


def _haversine(c1: str, c2: str) -> float:
    if c1 not in CITY_GEO or c2 not in CITY_GEO:
        return 0.0
    lat1, lon1 = CITY_GEO[c1]
    lat2, lon2 = CITY_GEO[c2]
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def match_scenes(text: str) -> tuple[list[str], int]:
    """命中话术词库，返回场景列表与命中次数。"""
    scenes: list[str] = []
    hits = 0
    for scene, words in SOCIAL_KEYWORDS.items():
        n = sum(1 for w in words if w and w in text)
        if n:
            scenes.append(scene)
            hits += n
    return scenes, hits


def extract(txn: dict, conn) -> tuple[list[dict], dict]:
    """提取单笔交易的全部风险特征。"""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (txn["user_id"],)).fetchone()
    payee = conn.execute("SELECT * FROM payees WHERE id = ?", (txn["payee_id"],)).fetchone()
    device = conn.execute("SELECT * FROM devices WHERE id = ?", (txn["device_id"],)).fetchone()
    if user is None or payee is None:
        raise ValueError("用户或收款方不存在")

    ts = _parse(txn["ts"])
    amount = float(txn["amount"])
    remark = txn.get("remark") or ""
    window_start = (ts - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")

    prev = conn.execute(
        "SELECT * FROM transactions WHERE user_id = ? AND ts < ? ORDER BY ts DESC LIMIT 1",
        (user["id"], txn["ts"]),
    ).fetchone()
    recent_60 = conn.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND ts >= ? AND ts <= ?",
        (user["id"], (ts - timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M:%S"), txn["ts"]),
    ).fetchone()["c"]
    device_used = conn.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND device_id = ? AND ts < ?",
        (user["id"], txn["device_id"], txn["ts"]),
    ).fetchone()["c"]
    device_sharing = conn.execute(
        "SELECT COUNT(DISTINCT user_id) AS c FROM transactions WHERE device_id = ?", (txn["device_id"],)
    ).fetchone()["c"]
    payee_seen = conn.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND payee_id = ? AND ts < ?",
        (user["id"], txn["payee_id"], txn["ts"]),
    ).fetchone()["c"]

    values: dict[str, tuple[float, str]] = {}

    # 1) 金额偏离度
    base = float(user["median_amount"] or user["avg_amount"] or 500)
    ratio = amount / base if base > 0 else 1.0
    v = _clamp(max((ratio - 2.0) / 6.0, (amount - 3000.0) / 12000.0))
    values["amount_dev"] = (v, f"本笔 {amount:,.0f} 元，为历史中位数 {base:,.0f} 元的 {ratio:.1f} 倍")

    # 2) 短时高频
    values["freq_burst"] = (_clamp((recent_60 - 1) / 3.0), f"近 60 分钟已发生 {recent_60} 笔交易")

    # 3) 时段异常
    hour = ts.hour
    night = 0.85 if 0 <= hour < 6 else (0.55 if 22 <= hour < 24 else 0.0)
    if abs(hour - int(user["usual_hour"])) >= 5:
        night = max(night, 0.35)
    values["night_txn"] = (night, f"交易时段 {hour:02d}:00，用户常用时段 {int(user['usual_hour']):02d}:00")

    # 4) 设备陌生度
    if device_used == 0:
        v, d = 1.0, "该设备在本账户下无历史交易记录"
    else:
        first_seen = _parse(device["first_seen"]) if device else ts
        days = (ts - first_seen).total_seconds() / 86400
        v = 0.55 if days < 3 else 0.05
        d = f"设备首次登录距今 {days:.1f} 天"
    values["new_device"] = (v, d)

    # 5) 设备异常
    dev_v, dev_d = 0.0, "设备环境正常"
    if device is not None:
        if device["is_emulator"]:
            dev_v, dev_d = 0.95, "检测到模拟器运行环境"
        elif device["is_rooted"]:
            dev_v, dev_d = 0.7, "设备已越狱 / Root"
        if device_sharing >= 3:
            dev_v = max(dev_v, 0.8)
            dev_d = f"同一设备近 3 天被 {device_sharing} 个账户使用"
    values["device_anomaly"] = (dev_v, dev_d)

    # 6) 位置跳跃
    geo_v, geo_d = 0.0, "位置与历史一致"
    if prev is not None and prev["location"] != txn["location"]:
        dist = _haversine(prev["location"], txn["location"])
        gap = max(0.2, (_parse(txn["ts"]) - _parse(prev["ts"])).total_seconds() / 3600)
        speed = dist / gap
        if speed > 800:
            geo_v = 1.0
        elif speed > 400:
            geo_v = 0.7
        elif speed > 200:
            geo_v = 0.4
        geo_d = f"{prev['location']} → {txn['location']}，{gap:.1f} 小时内位移 {dist:.0f} 公里"
    values["geo_jump"] = (geo_v, geo_d)

    # 7) 敏感操作
    pwd_v, pwd_d = 0.0, "近期无敏感操作"
    if user["last_security_at"]:
        gap_h = (ts - _parse(user["last_security_at"])).total_seconds() / 3600
        if 0 <= gap_h <= 24:
            pwd_v, pwd_d = 0.9, f"{gap_h:.1f} 小时前修改密码或换绑手机号"
        elif 24 < gap_h <= 72:
            pwd_v, pwd_d = 0.4, f"{gap_h:.0f} 小时内发生过敏感操作"
    values["pwd_change"] = (pwd_v, pwd_d)

    # 8) 收款方风险（画像 + 图谱结构）
    from .graph import payee_structural_risk

    graph_risk, graph_detail = payee_structural_risk(payee["account_no"])
    if payee["blacklist"]:
        payee_v, payee_d = 1.0, "收款账户命中涉诈黑名单"
    else:
        opened = max(0, int(payee["opened_days"]))
        fresh = 1.0 if opened < 30 else (0.5 if opened < 90 else 0.1)
        reports = _clamp(int(payee["report_count"]) / 5.0)
        payee_v = _clamp(0.45 * reports + 0.30 * fresh + 0.25 * graph_risk)
        payee_d = f"开户 {opened} 天、被举报 {payee['report_count']} 次、图谱风险 {graph_risk:.0%}"
    values["payee_risk"] = (payee_v, payee_d)

    # 9) 首次对手方
    values["payee_first_time"] = (
        (0.85 if payee_seen == 0 else 0.0),
        "与收款方无历史资金往来" if payee_seen == 0 else f"历史往来 {payee_seen} 笔",
    )

    # 10) 话术特征
    scenes, hits = match_scenes(f"{remark} {txn.get('scene_text', '')}")
    values["social_eng"] = (
        _clamp(0.45 * hits),
        (f"命中「{'、'.join(scenes)}」话术 {hits} 处" if hits else "备注文本无风险话术"),
    )

    # 11) 渠道异常
    values["channel_switch"] = (
        (0.55 if txn["channel"] != user["dominant_channel"] else 0.0),
        f"本次渠道 {txn['channel']}，常用渠道 {user['dominant_channel']}",
    )

    # 12) 余额清空率
    balance = float(user["balance"] or 0)
    drain = amount / balance if balance > 0 else 0.0
    values["balance_drain"] = (
        _clamp((drain - 0.5) / 0.5),
        f"本笔占可用余额 {drain:.0%}",
    )

    # 13) 图关联风险
    values["graph_risk"] = (graph_risk, graph_detail or "对手方未出现在可疑资金网络中")

    features: list[dict] = []
    for spec in FEATURE_SPECS:
        value, detail = values[spec["key"]]
        features.append(
            {
                "key": spec["key"],
                "name": spec["name"],
                "group": spec["group"],
                "weight": spec["weight"],
                "value": round(float(value), 3),
                "contribution": round(spec["weight"] * float(value), 4),
                "detail": detail,
            }
        )

    context = {
        "user": dict(user),
        "payee": dict(payee),
        "device": dict(device) if device else None,
        "scenes": scenes,
        "keyword_hits": hits,
        "payee_seen": payee_seen,
        "device_used": device_used,
        "recent_60": recent_60,
        "drain": drain,
    }
    return features, context
