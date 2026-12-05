"""
青盾 QingShield —— 硬规则层（Rule Layer）

规则层不参与打分排序，只做"兜底"：一旦命中，直接抬升风险分下限。
这种「模型打分 + 规则兜底」的双层结构是银行生产风控的通行做法：
既能用模型覆盖长尾，又能用规则保证监管红线不可被绕过。
"""
from __future__ import annotations


def _f(features: list[dict]) -> dict[str, dict]:
    return {f["key"]: f for f in features}


def evaluate(features: list[dict], context: dict) -> list[dict]:
    """返回命中的规则列表，每项含 code / name / floor / reason。"""
    m = _f(features)
    hits: list[dict] = []

    def add(code: str, name: str, floor: float, reason: str) -> None:
        hits.append({"code": code, "name": name, "floor": floor, "reason": reason})

    payee = context["payee"]
    scenes = context["scenes"]
    new_device = m["new_device"]["value"]
    payee_seen = context["payee_seen"]

    if payee["blacklist"]:
        add("R01", "涉诈账户直连", 96, "收款账户为总行涉诈名单账户，依据《反电信网络诈骗法》第十八条直接阻断")

    if ({"两卡出租"} & set(scenes)) and payee_seen == 0:
        add("R02", "两卡出租 / 跑分过账", 92, "备注出现「跑分、过账、走流水」等两卡出租话术，且为首次对手方")

    if m["pwd_change"]["value"] >= 0.9 and new_device >= 0.55 and m["amount_dev"]["value"] >= 0.4:
        add("R03", "疑似账户被盗", 88, "24 小时内改密 + 陌生设备登录 + 大额转出，符合账户接管攻击链")

    if m["balance_drain"]["value"] >= 0.8 and m["device_anomaly"]["value"] >= 0.7:
        add("R04", "虚拟账户清空", 86, "异常设备环境下发起接近全额余额的转出，疑似被操控")

    if m["graph_risk"]["value"] >= 0.6 and m["amount_dev"]["value"] >= 0.3:
        add("R05", "团伙资金归集", 84, "对手方处于资金归集/水房网络中，且本次金额异常")

    if m["payee_risk"]["value"] >= 0.55 and payee_seen == 0 and m["amount_dev"]["value"] >= 0.5:
        add("R06", "高危陌生对手方", 76, "首次交易对手方且画像高危，金额显著超出日常水平")

    if {"刷单返利", "虚假投资"} & set(scenes) and payee_seen == 0:
        add("R07", "典型诈骗话术", 72, "备注命中刷单返利 / 虚假投资话术，且为首次转账")

    if m["freq_burst"]["value"] >= 0.5 and new_device >= 0.8:
        add("R08", "陌生设备高频试探", 70, "陌生设备登录后短时间内连续多笔转账，符合试探性盗刷特征")

    if {"游戏交易"} & set(scenes) and new_device >= 1.0 and m["amount_dev"]["value"] >= 0.4:
        add("R09", "游戏交易诈骗", 68, "青年高频场景：陌生设备 + 游戏装备私下交易 + 金额异常")

    return hits
