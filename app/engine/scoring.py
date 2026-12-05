"""
青盾 QingShield —— 评分、分级与解释引擎

评分链路：
    13 项特征 → 加权求和得到 raw ∈ [0,1]
    → Logistic 校准映射到 0-100 分（可调斜率，便于按分行资产质量重标定）
    → 硬规则兜底取最大值
    → 阈值分级 → 处置动作 → 双语（客户/风控）解释文本

设计目标：任一结论都能被拆回到"哪几个特征、各自贡献多少"。
"""
from __future__ import annotations

import math

from .. import db
from ..config import CALIBRATION_CENTER, CALIBRATION_SLOPE, DECISION_BANDS, FEATURE_SPECS
from . import features as feature_engine
from . import rules as rule_engine

# 面向客户的自然语言模板（避免出现模型术语，降低理解成本）
CUSTOMER_TEMPLATE = {
    "amount_dev": "这笔金额比您平时的转账大不少（{detail}）",
    "new_device": "本次操作用的是我们没见过的设备（{detail}）",
    "payee_risk": "收款方账户存在风险记录（{detail}）",
    "social_eng": "转账备注里出现了常见诈骗话术（{detail}）",
    "freq_burst": "短时间内连续发起多笔转账（{detail}）",
    "graph_risk": "收款方与已知可疑资金网络存在关联（{detail}）",
    "device_anomaly": "当前设备环境不安全（{detail}）",
    "pwd_change": "您近期修改过密码或换绑过手机号（{detail}）",
    "geo_jump": "交易位置与上笔差异过大（{detail}）",
    "payee_first_time": "这是您第一次给这个账户转账（{detail}）",
    "balance_drain": "这笔转账几乎用掉了账户全部余额（{detail}）",
    "night_txn": "交易发生在您平时不常用的时段（{detail}）",
    "channel_switch": "本次使用的渠道与您平时不同（{detail}）",
}

# 面向风控专员的专业描述
ANALYST_TEMPLATE = {
    "amount_dev": "金额偏离度特征触发：{detail}",
    "new_device": "设备指纹不匹配：{detail}",
    "payee_risk": "对手方画像评分偏高：{detail}",
    "social_eng": "语义命中诈骗话术库：{detail}",
    "freq_burst": "行为序列出现短时高频：{detail}",
    "graph_risk": "图谱结构风险：{detail}",
    "device_anomaly": "设备环境异常：{detail}",
    "pwd_change": "敏感操作前置：{detail}",
    "geo_jump": "地理位置冲突：{detail}",
    "payee_first_time": "首次交易对手方：{detail}",
    "balance_drain": "余额集中转出：{detail}",
    "night_txn": "非习惯时段：{detail}",
    "channel_switch": "渠道漂移：{detail}",
}


def band_for(score: float, settings: dict | None = None) -> dict:
    """按当前治理阈值把分数映射为等级与处置动作（支持阈值实时调整）。"""
    if settings is None:
        settings = db.get_settings()
    cuts = [
        float(settings.get("threshold_warn", 35)),
        float(settings.get("threshold_stepup", 55)),
        float(settings.get("threshold_manual", 70)),
        float(settings.get("threshold_block", 85)),
    ]
    idx = 0
    while idx < len(cuts) and score >= cuts[idx]:
        idx += 1
    code = ["PASS", "WARN", "STEPUP", "MANUAL", "BLOCK"][idx]
    band = next((b for b in DECISION_BANDS if b["code"] == code), DECISION_BANDS[0])
    return {**band, "band_index": idx}


def calibrated(score_raw: float) -> float:
    """Logistic 校准：把加权和映射为符合业务直觉的 0-100 风险分。"""
    x = (score_raw - CALIBRATION_CENTER) * CALIBRATION_SLOPE
    try:
        p = 1.0 / (1.0 + math.exp(-x))
    except OverflowError:
        p = 0.0 if x < 0 else 1.0
    return round(100.0 * p, 1)


def explain(features: list[dict], rule_hits: list[dict], band: dict, context: dict) -> dict:
    """生成两份解释：给客户看的 3 条、给风控看的全量归因。"""
    ranked = sorted(features, key=lambda f: -f["contribution"])
    top = [f for f in ranked if f["contribution"] >= 0.01][:3] or ranked[:2]

    customer_lines = [
        CUSTOMER_TEMPLATE.get(f["key"], "检测到异常：{detail}").format(detail=f["detail"]) for f in top
    ]
    analyst_lines = [
        ANALYST_TEMPLATE.get(f["key"], "{name}：{detail}").format(name=f["name"], detail=f["detail"])
        for f in ranked
        if f["contribution"] >= 0.005
    ]

    if rule_hits:
        customer_lines.insert(0, f"该笔交易命中「{rule_hits[0]['name']}」风险规则，已暂缓处理")
        analyst_lines.insert(0, f"命中规则 {rule_hits[0]['code']} {rule_hits[0]['name']}：{rule_hits[0]['reason']}")

    total = sum(f["contribution"] for f in features) or 1e-9
    for f in ranked:
        f["share"] = round(f["contribution"] / total, 3)

    return {
        "customer": customer_lines[:4],
        "analyst": analyst_lines[:8],
        "top_factors": [
            {"name": f["name"], "share": f["share"], "detail": f["detail"]} for f in ranked[:5]
        ],
        "protective": [
            f"{f['name']}：{f['detail']}"
            for f in features
            if f["value"] <= 0.05 and f["weight"] >= 0.05
        ][:3],
        "advice": {
            "PASS": "交易正常，无需处理。",
            "WARN": "建议先电话联系收款方核实，平台会为您保留 2 小时冷静期，期间可随时撤销。",
            "STEPUP": "请通过人脸识别与交易口令确认是否本人操作；如非本人，请立即挂失。",
            "MANUAL": "交易已暂停，分行反诈专员将在 15 分钟内致电核实，请留意 95588 来电。",
            "BLOCK": "交易已阻断，账户资金安全。如属误判可一键申诉，我们将在 1 个工作日内复核。",
        }.get(band["code"], ""),
    }


def score_transaction(txn: dict, conn=None, settings: dict | None = None) -> dict:
    """对一笔交易完成全链路评分，返回可直接落库/展示的结构。"""
    close = False
    if conn is None:
        conn = db.connect()
        close = True
    try:
        features, context = feature_engine.extract(txn, conn)
    finally:
        if close:
            conn.close()

    if settings is None:
        settings = db.get_settings()

    raw = sum(f["contribution"] for f in features)
    core_score = calibrated(raw)
    rule_hits = rule_engine.evaluate(features, context)
    floor = max([r["floor"] for r in rule_hits], default=0.0)
    final = round(max(core_score, floor), 1)
    band = band_for(final, settings)
    exp = explain(features, rule_hits, band, context)

    return {
        "score": final,
        "raw": round(raw, 4),
        "model_score": core_score,
        "level": band["level"],
        "decision": band["code"],
        "action": band["action"],
        "sla": band["sla"],
        "color": band["color"],
        "rule_hits": rule_hits,
        "rule_hit": "、".join(f"{r['code']} {r['name']}" for r in rule_hits),
        "features": features,
        "explain": exp,
        "context": {
            "user_name": context["user"]["name"],
            "segment": context["user"]["segment"],
            "payee_name": context["payee"]["name"],
            "scenes": context["scenes"],
            "drain": round(context["drain"], 3),
        },
    }


def feature_importance() -> list[dict]:
    """全局特征权重表，用于模型治理页。"""
    return [
        {"key": s["key"], "name": s["name"], "group": s["group"], "weight": s["weight"], "desc": s["desc"]}
        for s in FEATURE_SPECS
    ]
