"""
青盾 QingShield —— 引擎单元测试

无第三方依赖，直接运行：
    python tests/test_engine.py
也兼容 pytest：
    pytest tests/test_engine.py -q

测试覆盖：特征权重体系、评分校准、分级阈值、硬规则兜底、图谱分析、案例检索。
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db  # noqa: E402
from app.config import CALIBRATION_CENTER, FEATURE_SPECS  # noqa: E402
from app.engine import cases, graph, scoring  # noqa: E402


def _conn():
    return db.connect()


def test_weights_sum_to_one():
    total = sum(f["weight"] for f in FEATURE_SPECS)
    assert abs(total - 1.0) < 1e-6, f"特征权重合计应为 1.00，实际 {total}"


def test_calibration_center_is_50():
    assert scoring.calibrated(CALIBRATION_CENTER) == 50.0
    assert scoring.calibrated(0.0) < 12, "低风险区间应给出个位数分数"
    assert scoring.calibrated(1.0) > 95
    # 单调性
    prev = -1
    for i in range(0, 101):
        cur = scoring.calibrated(i / 100)
        assert cur >= prev
        prev = cur


def test_band_boundaries():
    settings = {
        "threshold_warn": 35,
        "threshold_stepup": 55,
        "threshold_manual": 70,
        "threshold_block": 85,
    }
    assert scoring.band_for(10, settings)["code"] == "PASS"
    assert scoring.band_for(34.9, settings)["code"] == "PASS"
    assert scoring.band_for(35, settings)["code"] == "WARN"
    assert scoring.band_for(55, settings)["code"] == "STEPUP"
    assert scoring.band_for(70, settings)["code"] == "MANUAL"
    assert scoring.band_for(85, settings)["code"] == "BLOCK"
    assert scoring.band_for(100, settings)["code"] == "BLOCK"


def _txn(conn, user_id, payee_id, amount, device_id, remark="", channel="手机银行", location=None):
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {
        "user_id": user_id,
        "payee_id": payee_id,
        "amount": amount,
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "channel": channel,
        "device_id": device_id,
        "location": location or user["city"],
        "remark": remark,
    }


def test_normal_purchase_passes():
    conn = _conn()
    user = conn.execute("SELECT * FROM users LIMIT 1").fetchone()
    device = conn.execute("SELECT * FROM devices WHERE user_id = ? LIMIT 1", (user["id"],)).fetchone()
    payee = conn.execute("SELECT * FROM payees WHERE category = '商户' LIMIT 1").fetchone()
    result = scoring.score_transaction(_txn(conn, user["id"], payee["id"], 20, device["id"], "咖啡"), conn=conn)
    conn.close()
    assert 0 <= result["score"] <= 100
    assert result["decision"] in ("PASS", "WARN"), f"日常小额消费不应被强拦截，实际 {result['decision']}"
    assert len(result["features"]) == len(FEATURE_SPECS)
    assert abs(sum(f["contribution"] for f in result["features"]) - result["raw"]) < 1e-3


def test_blacklist_payee_is_blocked():
    conn = _conn()
    user = conn.execute("SELECT * FROM users LIMIT 1").fetchone()
    device = conn.execute("SELECT * FROM devices WHERE user_id = ? LIMIT 1", (user["id"],)).fetchone()
    payee = conn.execute("SELECT * FROM payees WHERE blacklist = 1 LIMIT 1").fetchone()
    result = scoring.score_transaction(
        _txn(conn, user["id"], payee["id"], 8800, device["id"], "客服指引 清算保证金"), conn=conn
    )
    conn.close()
    assert result["score"] >= 96
    assert result["decision"] == "BLOCK"
    assert any(r["code"] == "R01" for r in result["rule_hits"])
    assert result["explain"]["customer"], "必须给客户可读的解释"


def test_graph_analysis_shape():
    data = graph.analyze()
    assert data["stats"]["accounts"] > 0
    assert data["stats"]["edges"] > 0
    assert len(data["nodes"]) == data["stats"]["accounts"]
    assert len(data["groups"]) >= 1
    for node in data["nodes"]:
        assert 0 <= node["risk"] <= 1
        assert 0 <= node["pass_through"] <= 1.0001
    # 团伙成员必须出现在可疑账户里
    sus_ids = {n["id"] for n in data["suspicious"]}
    for g in data["groups"]:
        assert any(m["id"] in sus_ids for m in g["members"])


def test_case_search_ranks_relevant_case():
    hits = cases.search("刷单 垫付 返利")
    assert hits, "案例检索不应为空"
    assert hits[0]["category"] in ("刷单返利",), f"首条命中应为刷单类，实际 {hits[0]['title']}"
    assert hits[0]["similarity"] > 0.2


def test_model_metrics_are_reasonable():
    from app.api import model_metrics

    m = model_metrics()
    assert m["samples"] > 500
    assert 0.8 <= m["current"]["recall"] <= 1.0
    assert 0.8 <= m["current"]["precision"] <= 1.0
    assert m["current"]["fpr"] < 0.05


if __name__ == "__main__":
    funcs = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in funcs:
        try:
            fn()
            print(f"  ✓ {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  ✗ {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ✗ {fn.__name__}: {type(exc).__name__} {exc}")
    print(f"\n{len(funcs) - failed}/{len(funcs)} 通过")
    sys.exit(1 if failed else 0)
