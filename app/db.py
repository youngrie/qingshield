"""
青盾 QingShield —— 数据访问层

采用 SQLite 单文件库，零外部依赖、便于评委一键运行复现。
对外只暴露连接、查询与初始化函数，业务逻辑不直接拼 SQL。
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterable

from .config import DB_PATH, DEFAULT_SETTINGS

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    age               INTEGER NOT NULL,
    occupation        TEXT NOT NULL,
    segment           TEXT NOT NULL,          -- 青年学生 / 青年职场 / 新市民 / 其他
    city              TEXT NOT NULL,
    account_no        TEXT NOT NULL,
    phone             TEXT NOT NULL,
    balance           REAL NOT NULL,
    avg_amount        REAL NOT NULL,
    median_amount     REAL NOT NULL,
    dominant_channel  TEXT NOT NULL,
    usual_hour        INTEGER NOT NULL,
    last_security_at  TEXT,                   -- 最近一次改密/换绑时间
    risk_level        TEXT DEFAULT '正常',
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL,
    model        TEXT NOT NULL,
    fingerprint  TEXT NOT NULL,
    first_seen   TEXT NOT NULL,
    is_emulator  INTEGER DEFAULT 0,
    is_rooted    INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS payees (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    account_no   TEXT NOT NULL,
    bank         TEXT NOT NULL,
    category     TEXT NOT NULL,               -- 个人 / 商户 / 平台
    opened_days  INTEGER NOT NULL,
    blacklist    INTEGER DEFAULT 0,
    report_count INTEGER DEFAULT 0,
    tags         TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS transactions (
    id          TEXT PRIMARY KEY,
    txn_no      TEXT NOT NULL,
    user_id     TEXT NOT NULL DEFAULT '',   -- 空串表示账户间内部划转（团伙分层用）
    payee_id    TEXT NOT NULL DEFAULT '',
    from_account TEXT NOT NULL DEFAULT '',
    to_account   TEXT NOT NULL DEFAULT '',
    amount      REAL NOT NULL,
    ts          TEXT NOT NULL,
    channel     TEXT NOT NULL,
    device_id   TEXT NOT NULL,
    location    TEXT NOT NULL,
    ip          TEXT NOT NULL,
    remark      TEXT DEFAULT '',
    score       REAL NOT NULL,
    raw_score   REAL NOT NULL DEFAULT 0,
    level       TEXT NOT NULL,
    decision    TEXT NOT NULL,
    rule_hit    TEXT DEFAULT '',
    contrib     TEXT DEFAULT '[]',
    explain     TEXT DEFAULT '[]',
    status      TEXT DEFAULT '已完成',
    is_simulated INTEGER DEFAULT 0,
    label       TEXT DEFAULT ''            -- fraud / normal / hard_negative / internal，用于离线评估
);

CREATE TABLE IF NOT EXISTS cases (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    category   TEXT NOT NULL,
    scene      TEXT NOT NULL,
    script     TEXT NOT NULL,
    signals    TEXT NOT NULL,
    loss_range TEXT NOT NULL,
    advice     TEXT NOT NULL,
    keywords   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_txn_ts      ON transactions(ts);
CREATE INDEX IF NOT EXISTS idx_txn_user    ON transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_txn_payee   ON transactions(payee_id);
CREATE INDEX IF NOT EXISTS idx_txn_score   ON transactions(score);
CREATE INDEX IF NOT EXISTS idx_dev_user    ON devices(user_id);
"""


def connect() -> sqlite3.Connection:
    """打开数据库连接（行工厂返回 dict，便于直接序列化）。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def session():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(reset: bool = False) -> None:
    """建表并写入默认治理参数。reset=True 时清空重建。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if reset and DB_PATH.exists():
        for suffix in ("", "-wal", "-shm"):
            p = DB_PATH.with_name(DB_PATH.name + suffix)
            if p.exists():
                p.unlink()
    with session() as conn:
        conn.executescript(SCHEMA)
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO NOTHING",
                (key, str(value)),
            )


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    with session() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    with session() as conn:
        conn.execute(sql, tuple(params))


def executemany(sql: str, seq: Iterable[Iterable[Any]]) -> None:
    with session() as conn:
        conn.executemany(sql, seq)


def get_settings() -> dict:
    """读取治理参数，数值型自动转 float。"""
    with session() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    out: dict[str, Any] = {}
    for r in rows:
        raw = r["value"]
        try:
            out[r["key"]] = float(raw)
        except (TypeError, ValueError):
            out[r["key"]] = raw
    return out


def set_settings(values: dict) -> dict:
    with session() as conn:
        for k, v in values.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, json.dumps(v) if isinstance(v, (dict, list)) else str(v)),
            )
    return get_settings()
