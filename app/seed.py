"""
青盾 QingShield —— 演示数据生成器

用可复现的随机种子构造一套"像真的"的业务数据：
    320 名青年客户 / 460 台设备 / 150 个收款方 / 约 1400 笔交易 / 10 个诈骗剧本
其中刻意埋入 3 个跑分团伙的资金网络（多级归集）与 30 笔"疑似误报"样本，
用于同时展示模型对真阳性的识别力与对正常大额场景的容忍度。

运行：python -m app.seed
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta

from . import db
from .engine.cases import CASES
from .engine.scoring import score_transaction

SURNAMES = list("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦许何吕施张孔曹严华金魏陶姜谢邹苏潘葛范彭鲁韦马苗方俞任袁柳")
GIVEN = [
    "子涵", "雨欣", "浩然", "思远", "嘉怡", "一诺", "梓萱", "俊杰", "梦琪", "宇轩",
    "欣怡", "博文", "若曦", "泽宇", "诗涵", "明轩", "佳琪", "晨阳", "雨桐", "天佑",
    "可欣", "子豪", "艺涵", "嘉豪", "佳宁", "沐宸", "书瑶", "亦辰",
]

CITIES = [
    ("北京", 10), ("上海", 9), ("广州", 8), ("深圳", 8), ("杭州", 7), ("成都", 6),
    ("武汉", 6), ("西安", 5), ("南京", 5), ("重庆", 5), ("长沙", 4), ("郑州", 4),
    ("苏州", 3), ("青岛", 3), ("昆明", 2), ("哈尔滨", 2), ("乌鲁木齐", 1), ("三亚", 1),
]

SEGMENTS = [
    ("青年学生", 46, (18, 24), ["学生"]),
    ("青年职场", 38, (23, 35), ["程序员", "教师", "护士", "销售", "设计师", "运营", "会计", "工程师"]),
    ("新市民", 16, (22, 40), ["外卖骑手", "家政", "店员", "技工", "主播"]),
]

CHANNELS = ["手机银行", "网上银行", "第三方支付", "柜面", "ATM"]
MODELS = ["iPhone 15", "小米 14", "HUAWEI Mate 60", "OPPO Reno11", "vivo X100", "荣耀 Magic6", "iPhone 13"]

MERCHANTS = [
    ("美团外卖", "餐饮", 900), ("瑞幸咖啡", "餐饮", 700), ("京东商城", "电商", 2200),
    ("天猫超市", "电商", 2400), ("中国移动话费", "缴费", 3000), ("国家电网", "缴费", 2800),
    ("校园一卡通", "校园", 1500), ("中国铁路 12306", "出行", 2600), ("滴滴出行", "出行", 1800),
    ("盒马鲜生", "商超", 1100), ("屈臣氏", "零售", 1400), ("星巴克", "餐饮", 1200),
    ("拼多多", "电商", 1600), ("网易云音乐", "订阅", 2000), ("腾讯视频会员", "订阅", 2100),
]

FRIEND_REMARKS = ["转账给室友", "AA 吃饭", "还上次的钱", "生日红包", "宿舍水电费", "社团活动费"]

NORMAL_PAYEE_NAMES = ["王梓轩", "李思远", "张晓萌", "陈浩然", "刘雨欣", "赵启明"]


def _weighted(rng: random.Random, pairs: list[tuple]) -> tuple:
    total = sum(p[1] for p in pairs)
    x = rng.uniform(0, total)
    acc = 0.0
    for item in pairs:
        acc += item[1]
        if x <= acc:
            return item[0]
    return pairs[-1][0]


def _acct(rng: random.Random) -> str:
    return "6222" + "".join(str(rng.randint(0, 9)) for _ in range(12))


def _phone(rng: random.Random) -> str:
    return rng.choice(["138", "139", "150", "151", "159", "176", "182", "188"]) + "".join(
        str(rng.randint(0, 9)) for _ in range(8)
    )


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def build(seed: int = 2026, reset: bool = True, verbose: bool = True) -> dict:
    rng = random.Random(seed)
    db.init_db(reset=reset)
    now = datetime.now().replace(second=0, microsecond=0)

    # ------------------------------------------------ 1. 客户
    users: dict[str, dict] = {}
    used_names: set[str] = set()
    devices: dict[str, dict] = {}
    for i in range(320):
        seg = _weighted(rng, [(s, s[1]) for s in SEGMENTS])
        name = rng.choice(SURNAMES) + rng.choice(GIVEN)
        while name in used_names:
            name = rng.choice(SURNAMES) + rng.choice(GIVEN)
        used_names.add(name)
        city = _weighted(rng, [(c, c[1]) for c in CITIES])[0]
        age = rng.randint(seg[2][0], seg[2][1])
        student = seg[0] == "青年学生"
        balance = round(rng.uniform(600, 8000) if student else rng.uniform(2000, 90000), 2)
        median = round(rng.uniform(40, 320) if student else rng.uniform(260, 2600), 2)
        uid = f"U{i + 1:04d}"
        users[uid] = {
            "id": uid,
            "name": name,
            "age": age,
            "occupation": rng.choice(seg[3]),
            "segment": seg[0],
            "city": city,
            "account_no": _acct(rng),
            "phone": _phone(rng),
            "balance": balance,
            "avg_amount": round(median * rng.uniform(1.2, 1.8), 2),
            "median_amount": median,
            "dominant_channel": "手机银行" if rng.random() < 0.82 else rng.choice(CHANNELS[1:]),
            "usual_hour": rng.randint(9, 21),
            "last_security_at": None,
            "created_at": _fmt(now - timedelta(days=rng.randint(400, 2500))),
        }
        # 主设备
        clear = rng.random() < 0.05
        did = f"D{len(devices) + 1:04d}"
        devices[did] = {
            "id": did,
            "user_id": uid,
            "model": rng.choice(MODELS),
            "fingerprint": f"{rng.getrandbits(32):08x}",
            "first_seen": _fmt(now - timedelta(days=rng.randint(60, 700))),
            "is_emulator": 0,
            "is_rooted": 1 if clear and rng.random() < 0.35 else 0,
        }
        users[uid]["primary_device"] = did

    # ------------------------------------------------ 2. 收款方
    payees: dict[str, dict] = {}

    def add_payee(name, category, bank, opened_days, blacklist=0, reports=0, tags=None) -> str:
        pid = f"P{len(payees) + 1:04d}"
        payees[pid] = {
            "id": pid,
            "name": name,
            "account_no": _acct(rng),
            "bank": bank,
            "category": category,
            "opened_days": opened_days,
            "blacklist": blacklist,
            "report_count": reports,
            "tags": tags or [],
        }
        return pid

    normal_merchants = []
    for name, cat, days in MERCHANTS:
        pid = add_payee(name, "商户", "中国工商银行", days)
        payees[pid]["tag_group"] = "merchant"
        normal_merchants.append(pid)

    friends = [add_payee(n, "个人", "中国工商银行", rng.randint(300, 2000)) for n in NORMAL_PAYEE_NAMES]

    # 正常但"新开户"的对手方：房租、学费、二手交易，用于检验误报
    legit_new = [add_payee(f"房东-{n}", "个人", "中国工商银行", rng.randint(8, 40)) for n in ["张伟", "李娜", "周敏"]]

    # 涉诈黑名单账户
    blacklist_payees = [
        add_payee(f"涉诈账户-{n}", "个人", rng.choice(["某城商行", "某农商行", "第三方支付"]), rng.randint(2, 20), 1, rng.randint(3, 12), ["黑名单", "涉诈"])
        for n in ["9317", "4402", "7781", "2056", "6734"]
    ]

    # 被多次举报但尚未进黑名单的账户：模型需要自己"打高分"
    reported_payees = [
        add_payee(f"高风险个人-{n}", "个人", rng.choice(["某城商行", "第三方支付"]), rng.randint(3, 45),
                  blacklist=0, reports=rng.randint(3, 9), tags=["涉诈", "多头收款"])
        for n in ["1024", "3097", "5561", "8823"]
    ]

    # 3 个跑分团伙：归集账户 + 5 个中间账户 + 1 个出境账户
    mule_groups: list[dict] = []
    for gi in range(3):
        collector = add_payee(f"归集账户-{gi + 1}", "个人", "某农商行", rng.randint(3, 15), 1, rng.randint(5, 15), ["归集", "跑分", "黑名单"])
        mules = [
            add_payee(f"中转账户-{gi + 1}{mi + 1}", "个人", "某城商行", rng.randint(2, 12), 0, rng.randint(1, 6), ["跑分", "水房"])
            for mi in range(5)
        ]
        outbound = add_payee(f"境外账户-{gi + 1}", "平台", "第三方支付", rng.randint(30, 90), 0, 0, ["虚拟币"])
        mule_groups.append({"collector": collector, "mules": mules, "outbound": outbound})

    # ------------------------------------------------ 3. 案例库
    db.executemany(
        "INSERT INTO cases(id,title,category,scene,script,signals,loss_range,advice,keywords) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        [
            (c["id"], c["title"], c["category"], c["scene"], c["script"], c["signals"], c["loss_range"], c["advice"], c["keywords"])
            for c in CASES
        ],
    )

    # ------------------------------------------------ 4. 交易
    raw_txns: list[dict] = []

    def new_device(user_id: str, ts: datetime, emulator: bool = False, rooted: bool = False) -> str:
        did = f"D{len(devices) + 1:04d}"
        devices[did] = {
            "id": did,
            "user_id": user_id,
            "model": rng.choice(MODELS),
            "fingerprint": f"{rng.getrandbits(32):08x}",
            "first_seen": _fmt(ts),
            "is_emulator": 1 if emulator else 0,
            "is_rooted": 1 if rooted else 0,
        }
        return did

    def add_txn(user_id, payee_id, amount, ts, remark, device_id=None, location=None, channel=None, kind="normal"):
        u = users[user_id]
        if ts > now:  # 未来时间回落到今天之前，保证趋势图自然
            ts = now - timedelta(minutes=rng.randint(20, 300))
        if amount > u["balance"]:
            u["balance"] = round(amount * rng.uniform(1.05, 3.0), 2)
        raw_txns.append(
            {
                "user_id": user_id,
                "payee_id": payee_id,
                "amount": round(amount, 2),
                "ts": _fmt(ts),
                "channel": channel or (u["dominant_channel"] if rng.random() < 0.85 else rng.choice(CHANNELS)),
                "device_id": device_id or u["primary_device"],
                "location": location or u["city"],
                "ip": f"{rng.choice(['117.136', '223.104', '39.144', '112.17'])}.{rng.randint(1, 254)}.{rng.randint(1, 254)}",
                "remark": remark,
                "kind": kind,
            }
        )

    # 4.1 日常交易（低风险主体）
    for uid, u in users.items():
        n = rng.randint(3, 6)
        for _ in range(n):
            day = rng.randint(0, 6)
            hour = min(23, max(6, int(rng.gauss(u["usual_hour"], 3))))
            ts = now - timedelta(days=day, hours=rng.randint(0, 8)) 
            ts = ts.replace(hour=hour, minute=rng.randint(0, 59))
            if rng.random() < 0.62:
                pid = rng.choice(normal_merchants)
                amt = max(6, u["median_amount"] * rng.uniform(0.2, 1.6))
                remark = rng.choice(["", "", "午餐", "话费充值", "购物", "会员订阅"])
            else:
                pid = rng.choice(friends)
                amt = max(20, u["median_amount"] * rng.uniform(0.3, 2.0))
                remark = rng.choice(FRIEND_REMARKS)
            add_txn(uid, pid, amt, ts, remark)

    # 4.2 正常大额（易误报的"硬负样本"）：房租、学费、买电脑
    for uid, u in users.items():
        if rng.random() < 0.09:
            ts = now - timedelta(days=rng.randint(1, 6), hours=rng.randint(1, 6))
            pid = rng.choice(legit_new)
            amt = u["median_amount"] * rng.uniform(8, 25)
            add_txn(uid, pid, amt, ts, rng.choice(["房租押一付三", "学费", "买电脑", "培训课程"]), kind="hard_negative")

    # 4.3 诈骗场景
    students = [k for k, v in users.items() if v["segment"] == "青年学生"]
    workers = [k for k, v in users.items() if v["segment"] != "青年学生"]

    def pick(pool):
        return rng.choice(list(pool))

    scenarios = [
        ("刷单返利", 26), ("游戏交易", 22), ("冒充客服", 18), ("虚假投资", 16),
        ("校园贷", 12), ("两卡出租", 14), ("冒充熟人", 14), ("虚假购物", 10), ("境外招工", 6),
    ]
    for scene, count in scenarios:
        for _ in range(count):
            uid = pick(students if scene in ("刷单返利", "游戏交易", "校园贷", "两卡出租") else users.keys())
            u = users[uid]
            ts = now - timedelta(days=rng.randint(0, 6), hours=rng.randint(0, 5))
            ts = ts.replace(hour=rng.choice([0, 1, 2, 20, 21, 22, 23, 13, 14]), minute=rng.randint(0, 59))
            device = u["primary_device"]
            emu = False

            if scene == "刷单返利":
                pid = rng.choice(mule_groups[0]["mules"])
                amt = rng.choice([88, 188, 388, 688, 1888, 3888]) * rng.uniform(0.9, 1.1)
                remark = f"刷单垫付第{rng.randint(2, 6)}单 佣金日结"
            elif scene == "游戏交易":
                pid = add_payee(f"个人-{rng.randint(1000, 9999)}", "个人", "某城商行", rng.randint(1, 20), 0, rng.randint(0, 2))
                amt = rng.uniform(280, 3200)
                remark = rng.choice(["游戏皮肤 私下交易 尾款", "装备代练 直接转账", "点券充值折扣 扫码"])
                if rng.random() < 0.6:
                    device = new_device(uid, ts)
            elif scene == "冒充客服":
                pid = rng.choice(reported_payees)
                amt = rng.uniform(2000, 26000)
                remark = rng.choice(["退款验证资金 需解冻", "订单异常理赔 保证金", "客服指引 清算保证金"])
                emu = rng.random() < 0.4
            elif scene == "虚假投资":
                pid = rng.choice(blacklist_payees) if rng.random() < 0.3 else rng.choice(reported_payees)
                amt = rng.uniform(8000, 68000)
                remark = rng.choice(["导师带单 充值", "内部打新额度 转账", "量化账户 收益翻倍"])
            elif scene == "校园贷":
                pid = rng.choice(reported_payees)
                amt = rng.uniform(4000, 30000)
                remark = "注销校园贷 征信清算"
            elif scene == "两卡出租":
                pid = rng.choice(mule_groups[1]["mules"])
                amt = rng.uniform(3000, 22000)
                remark = rng.choice(["跑分过账 日结佣金", "走流水 借卡过账"])
            elif scene == "冒充熟人":
                pid = add_payee(f"个人-{rng.randint(1000, 9999)}", "个人", "某农商行", rng.randint(1, 30))
                amt = rng.uniform(1200, 9000)
                remark = rng.choice(["我换号了 急用先垫一下", "辅导员急用 明天还你", "在开会 不方便接电话"])
                if rng.random() < 0.5:
                    device = new_device(uid, ts)
            elif scene == "虚假购物":
                pid = add_payee(f"个人-{rng.randint(1000, 9999)}", "个人", "第三方支付", rng.randint(1, 15))
                amt = rng.uniform(180, 2800)
                remark = rng.choice(["定金 尾款 扫码付款", "代购低价 私下交易"])
            else:  # 境外招工
                pid = rng.choice(blacklist_payees) if rng.random() < 0.5 else rng.choice(reported_payees)
                amt = rng.uniform(2000, 8000)
                remark = "境外高薪 中介费 包机票"

            if emu:
                device = new_device(uid, ts, emulator=True)
            add_txn(uid, pid, amt, ts, remark, device_id=device, kind="fraud")

    # 4.4 账户接管：改密 + 陌生设备 + 大额转出
    for uid in rng.sample(list(users.keys()), 12):
        u = users[uid]
        ts = now - timedelta(days=rng.randint(0, 5), hours=rng.randint(0, 4))
        u["last_security_at"] = _fmt(ts - timedelta(hours=rng.randint(1, 5)))
        dev = new_device(uid, ts, rooted=True)
        pid = rng.choice(blacklist_payees)
        add_txn(uid, pid, u["balance"] * rng.uniform(0.6, 0.95), ts, "转账", device_id=dev, kind="fraud")
        u["balance"] = round(u["balance"] * 0.2 + 500, 2)

    # ------------------------------------------------ 5. 落库并逐笔评分
    with db.session() as conn:
        for uid, u in users.items():
            conn.execute(
                "INSERT INTO users(id,name,age,occupation,segment,city,account_no,phone,balance,avg_amount,"
                "median_amount,dominant_channel,usual_hour,last_security_at,risk_level,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (u["id"], u["name"], u["age"], u["occupation"], u["segment"], u["city"], u["account_no"],
                 u["phone"], u["balance"], u["avg_amount"], u["median_amount"], u["dominant_channel"],
                 u["usual_hour"], u["last_security_at"], "正常", u["created_at"]),
            )
        for d in devices.values():
            conn.execute(
                "INSERT INTO devices(id,user_id,model,fingerprint,first_seen,is_emulator,is_rooted) VALUES(?,?,?,?,?,?,?)",
                (d["id"], d["user_id"], d["model"], d["fingerprint"], d["first_seen"], d["is_emulator"], d["is_rooted"]),
            )
        for p in payees.values():
            conn.execute(
                "INSERT INTO payees(id,name,account_no,bank,category,opened_days,blacklist,report_count,tags) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (p["id"], p["name"], p["account_no"], p["bank"], p["category"], p["opened_days"],
                 p["blacklist"], p["report_count"], json.dumps(p["tags"], ensure_ascii=False)),
            )
        conn.commit()

        raw_txns.sort(key=lambda t: t["ts"])
        settings = db.get_settings()
        counts = {"PASS": 0, "WARN": 0, "STEPUP": 0, "MANUAL": 0, "BLOCK": 0}
        high_risk_users: dict[str, float] = {}
        for i, t in enumerate(raw_txns, start=1):
            tid = f"T{i:06d}"
            txn_no = f"{datetime.now():%Y%m%d}{i:08d}"
            conn.execute(
                "INSERT INTO transactions(id,txn_no,user_id,payee_id,from_account,to_account,amount,ts,channel,"
                "device_id,location,ip,remark,score,level,decision,status,label) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,'待评','PASS','已完成',?)",
                (tid, txn_no, t["user_id"], t["payee_id"], users[t["user_id"]]["account_no"],
                 payees[t["payee_id"]]["account_no"], t["amount"], t["ts"], t["channel"], t["device_id"],
                 t["location"], t["ip"], t["remark"], t["kind"]),
            )
            result = score_transaction({"user_id": t["user_id"], "payee_id": t["payee_id"], "amount": t["amount"],
                                        "ts": t["ts"], "channel": t["channel"], "device_id": t["device_id"],
                                        "location": t["location"], "remark": t["remark"]},
                                       conn=conn, settings=settings)
            conn.execute(
                "UPDATE transactions SET score=?, raw_score=?, level=?, decision=?, rule_hit=?, contrib=?, explain=? WHERE id=?",
                (result["score"], result["raw"], result["level"], result["decision"], result["rule_hit"],
                 json.dumps(result["features"], ensure_ascii=False),
                 json.dumps(result["explain"], ensure_ascii=False), tid),
            )
            counts[result["decision"]] = counts.get(result["decision"], 0) + 1
            prev = high_risk_users.get(t["user_id"], 0)
            high_risk_users[t["user_id"]] = max(prev, result["score"])
            if i % 120 == 0:
                conn.commit()

        # ------------------------------------------------ 6. 团伙内部划转（构建图谱分层）
        internal: list[tuple] = []
        for gi, g in enumerate(mule_groups):
            received = 0.0
            last_out = None
            for mid in g["mules"]:
                hits = [t for t in raw_txns if t["payee_id"] == mid]
                inflow = sum(t["amount"] for t in hits)
                if inflow <= 0:
                    continue
                received += inflow
                last_in = max(t["ts"] for t in hits)
                out_ts = datetime.strptime(last_in, "%Y-%m-%d %H:%M:%S") + timedelta(
                    hours=rng.uniform(0.5, 3.5), minutes=rng.randint(0, 59)
                )
                out_ts = min(out_ts, now - timedelta(minutes=5))
                last_out = max(last_out, out_ts) if last_out else out_ts
                internal.append(
                    (payees[mid]["account_no"], payees[g["collector"]]["account_no"],
                     round(inflow * rng.uniform(0.82, 0.95), 2), out_ts)
                )
            if received > 0:
                settle = (last_out or now) + timedelta(hours=rng.uniform(1, 3))
                internal.append(
                    (payees[g["collector"]]["account_no"], payees[g["outbound"]]["account_no"],
                     round(received * 0.80, 2), settle)
                )
                # 归集账户再小额拆分给两个子账户，制造"多进多出"结构
                for _ in range(2):
                    internal.append(
                        (payees[g["collector"]]["account_no"], payees[rng.choice(g["mules"])]["account_no"],
                         round(received * rng.uniform(0.03, 0.05), 2), settle + timedelta(minutes=rng.randint(20, 90)))
                    )

        k = len(raw_txns)
        for j, (fa, ta, amt, ts) in enumerate(internal, start=1):
            conn.execute(
                "INSERT INTO transactions(id,txn_no,user_id,payee_id,from_account,to_account,amount,ts,channel,"
                "device_id,location,ip,remark,score,level,decision,status,label) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,'内部划转','OBSERVE','已完成','internal')",
                (f"T{k + j:06d}", f"INT{datetime.now():%Y%m%d}{j:05d}", "", "", fa, ta, amt, _fmt(ts),
                 "柜面", "", "境外" if "境外" in ta else "北京", "", "资金划转"),
            )

        # 客户风险等级回写
        for uid, score in high_risk_users.items():
            level = "高危" if score >= 85 else ("关注" if score >= 70 else "正常")
            conn.execute("UPDATE users SET risk_level=? WHERE id=?", (level, uid))
        conn.commit()

    # 刷新图谱缓存
    from .engine import graph

    graph.invalidate()

    stats = {
        "users": len(users),
        "devices": len(devices),
        "payees": len(payees),
        "transactions": len(raw_txns) + len(internal),
        "distribution": counts,
        "blocked_amount": round(
            sum(t["amount"] for t in raw_txns if high_risk_users.get(t["user_id"], 0) >= 85), 2
        ),
    }
    if verbose:
        print(f"[青盾] 数据生成完成（seed={seed}）")
        for key, value in stats.items():
            print(f"  {key}: {value}")
    return stats


if __name__ == "__main__":
    build()
