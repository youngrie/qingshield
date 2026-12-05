"""
青盾 QingShield —— 全局配置与模型参数

本文件集中管理：路径、特征体系、权重、分级阈值与处置策略。
风控模型的关键参数全部外置，便于评委现场演示"阈值可调"的治理能力。
"""
from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------- 路径
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
DB_PATH = DATA_DIR / "qingshield.db"

APP_NAME = "青盾 QingShield"
APP_SUBTITLE = "面向青年群体的 AI 账户安全守护平台"
VERSION = "1.0.0"

# ---------------------------------------------------------------- 特征体系
# weight 合计 1.00；value ∈ [0,1] 为归一化后的风险强度
# contribution = weight * value，用于"可解释归因"（贡献度分解）
FEATURE_SPECS: list[dict] = [
    {
        "key": "payee_risk",
        "name": "收款方风险",
        "group": "对手方",
        "weight": 0.14,
        "desc": "收款账户黑名单命中、开户时长、被举报次数、资金归集度",
    },
    {
        "key": "new_device",
        "name": "设备陌生度",
        "group": "设备",
        "weight": 0.11,
        "desc": "本次交易设备是否首次登录 / 登录不足 3 天",
    },
    {
        "key": "amount_dev",
        "name": "金额偏离度",
        "group": "行为基线",
        "weight": 0.10,
        "desc": "相对用户历史金额中位数的偏离倍数",
    },
    {
        "key": "social_eng",
        "name": "话术特征",
        "group": "语义",
        "weight": 0.10,
        "desc": "转账备注与场景文本中的诈骗话术关键词命中",
    },
    {
        "key": "freq_burst",
        "name": "短时高频",
        "group": "行为基线",
        "weight": 0.09,
        "desc": "近 60 分钟内交易笔数（试探性小额转账的典型特征）",
    },
    {
        "key": "graph_risk",
        "name": "图关联风险",
        "group": "图谱",
        "weight": 0.09,
        "desc": "对手方在资金网络中的结构性风险（水房、归集、环路）",
    },
    {
        "key": "device_anomaly",
        "name": "设备异常",
        "group": "设备",
        "weight": 0.07,
        "desc": "模拟器 / 越狱 Root / 多账号共用同一设备",
    },
    {
        "key": "pwd_change",
        "name": "敏感操作",
        "group": "行为基线",
        "weight": 0.07,
        "desc": "24 小时内改密、换绑手机号等敏感操作（账户被盗前置信号）",
    },
    {
        "key": "geo_jump",
        "name": "位置跳跃",
        "group": "环境",
        "weight": 0.06,
        "desc": "与上一笔交易位置的距离 / 时间比，识别「不可能旅行」",
    },
    {
        "key": "payee_first_time",
        "name": "首次对手方",
        "group": "对手方",
        "weight": 0.05,
        "desc": "与收款方历史上无任何资金往来",
    },
    {
        "key": "balance_drain",
        "name": "余额清空率",
        "group": "行为基线",
        "weight": 0.05,
        "desc": "单笔金额占账户可用余额的比例",
    },
    {
        "key": "night_txn",
        "name": "时段异常",
        "group": "环境",
        "weight": 0.04,
        "desc": "凌晨 0-6 点、深夜 22-24 点的非习惯时段交易",
    },
    {
        "key": "channel_switch",
        "name": "渠道异常",
        "group": "环境",
        "weight": 0.03,
        "desc": "偏离用户长期使用的主要交易渠道",
    },
]

FEATURE_WEIGHT_TOTAL = round(sum(f["weight"] for f in FEATURE_SPECS), 4)

# 评分校准：score = 100 / (1 + exp(-(raw - CENTER) * SLOPE))
CALIBRATION_CENTER = 0.30
CALIBRATION_SLOPE = 8.0

# ---------------------------------------------------------------- 分级处置
# 分数区间 → 风险等级 + 处置动作（先保护、后解释、可申诉）
DECISION_BANDS: list[dict] = [
    {
        "code": "PASS",
        "level": "低风险",
        "min": 0,
        "max": 35,
        "action": "无感放行",
        "sla": "实时",
        "color": "#16A34A",
        "desc": "不打扰用户，正常入账",
    },
    {
        "code": "WARN",
        "level": "关注",
        "min": 35,
        "max": 55,
        "action": "弹窗提醒 + 延迟 2 小时到账",
        "sla": "2 小时",
        "color": "#CA8A04",
        "desc": "推送同款骗局预警，给出 2 小时冷静期",
    },
    {
        "code": "STEPUP",
        "level": "中风险",
        "min": 55,
        "max": 70,
        "action": "强验证（人脸 + 交易口令）",
        "sla": "5 分钟",
        "color": "#EA580C",
        "desc": "打断自动化脚本，确认是否为本人意愿",
    },
    {
        "code": "MANUAL",
        "level": "高风险",
        "min": 70,
        "max": 85,
        "action": "暂停交易 + 转人工复核",
        "sla": "15 分钟",
        "color": "#DC2626",
        "desc": "生成工单直连分行反诈专员，电话核实",
    },
    {
        "code": "BLOCK",
        "level": "极高风险",
        "min": 85,
        "max": 100,
        "action": "拦截并冻结对手方收款能力",
        "sla": "实时",
        "color": "#991B1B",
        "desc": "命中黑名单或团伙特征，直接阻断并上报",
    },
]

# ---------------------------------------------------------------- 默认治理参数
DEFAULT_SETTINGS = {
    "threshold_warn": 35.0,
    "threshold_stepup": 55.0,
    "threshold_manual": 70.0,
    "threshold_block": 85.0,
    "graph_window_hours": 168,
    "alert_suppress_minutes": 30,
    "model_version": "QS-Risk-v1.0",
}

# ---------------------------------------------------------------- 话术词库
# 青年群体高频诈骗场景关键词，按场景分组，便于生成"命中说明"
SOCIAL_KEYWORDS: dict[str, list[str]] = {
    "刷单返利": ["刷单", "返利", "垫付", "任务", "佣金", "做单", "抢单", "本金返还"],
    "游戏交易": ["游戏", "装备", "皮肤", "代练", "账号出售", "点券", "充值折扣"],
    "冒充客服": ["退款", "客服", "理赔", "订单异常", "解冻", "保证金", "验证资金"],
    "虚假投资": ["稳赚", "内幕", "打新", "荐股", "量化", "收益翻倍", "导师", "带单"],
    "校园贷": ["注销校园贷", "征信", "助学", "免息", "分期", "额度套现"],
    "两卡出租": ["租卡", "借卡", "跑分", "过账", "走流水", "日结"],
    "冒充熟人": ["换号", "新号码", "领导", "辅导员", "急用", "先垫"],
    "虚假购物": ["低价", "代购", "尾款", "私聊", "扫码付款", "私下交易"],
    "境外招工": ["高薪", "包机票", "境外", "缅北", "客服岗位", "月入过万"],
}

# 高风险收款方标签
PAYEE_RISK_TAGS = ["黑名单", "涉诈", "跑分", "水房", "归集", "赌博", "虚拟币", "多头收款"]
