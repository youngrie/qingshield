"""
青盾 QingShield —— 反诈案例智库与相似案例检索

案例不只是"知识科普"，而是风控的解释素材：
当一笔交易被拦截，系统会自动检索"同款骗局"，把这笔交易放进具体剧本里讲给用户听。
检索算法：字符二元组余弦 / Jaccard + 场景词加权，无需向量服务即可离线运行。
"""
from __future__ import annotations

from .. import db

CASES: list[dict] = [
    {
        "id": "C001",
        "title": "刷单返利：前 3 单真返，第 4 单吞本金",
        "category": "刷单返利",
        "scene": "大学生在社交平台看到「日结 300、动动手指」的兼职广告，被拉入任务群，前几单垫付 50-200 元均正常返现，随后被要求垫付 3000 元以上「大单」，以「任务未完成、需连做三单」为由拒绝退款。",
        "script": "「这单做完连本带佣一起返」「你操作超时了，要再做一单解冻」「系统检测到异常，需缴纳保证金」",
        "signals": "首次对手方；金额阶梯式放大；深夜或课间高频转账；备注含刷单、垫付、佣金；收款方为个人账户而非平台对公账户",
        "loss_range": "2,000 - 80,000 元",
        "advice": "任何要求先垫付的兼职都是诈骗。银行侧对「首次对手方 + 垫付话术 + 金额阶梯放大」应直接延迟到账并推送预警。",
        "keywords": "刷单 返利 垫付 佣金 兼职 日结 任务 抢单 本金",
    },
    {
        "id": "C002",
        "title": "游戏装备私下交易：脱离平台的「担保交易」",
        "category": "游戏交易",
        "scene": "玩家在游戏内或二手平台谈好装备价格，对方以「平台抽成高」为由要求加微信私下转账，收款后拉黑。",
        "script": "「走平台要抽 20%，加我微信直接转」「我先给你截图看装备」「客服说要交保证金才能发货」",
        "signals": "青年客群；小额高频；备注含装备、皮肤、点券；对手方为个人账户；交易发生在新设备上",
        "loss_range": "300 - 15,000 元",
        "advice": "虚拟物品交易务必走官方寄售平台。银行可对游戏话术 + 陌生对手方的组合做弹窗提醒。",
        "keywords": "游戏 装备 皮肤 点券 代练 账号 私下 担保 充值折扣",
    },
    {
        "id": "C003",
        "title": "冒充客服退款：屏幕共享带你「操作退款」",
        "category": "冒充客服",
        "scene": "自称电商/物流客服来电，称订单异常可三倍赔付，引导下载会议软件共享屏幕，进而操控受害者转账或开通贷款。",
        "script": "「您的订单异常，我们双倍赔付」「请打开屏幕共享，我教您操作」「需要验证您的资金流水」",
        "signals": "夜间来电后立即转账；备注含退款、理赔、验证资金；设备开启屏幕共享；短时间内多笔转出",
        "loss_range": "1,000 - 200,000 元",
        "advice": "正规客服不会要求屏幕共享或转账验证。银行侧识别「屏幕共享 + 转账」组合应触发强验证。",
        "keywords": "客服 退款 理赔 订单异常 屏幕共享 验证资金 解冻 保证金",
    },
    {
        "id": "C004",
        "title": "虚假投资理财：「导师带单」的杀猪盘",
        "category": "虚假投资",
        "scene": "社交软件结识「投资导师」，前期小额盈利建立信任，随后诱导在虚假 APP 充值，以「缴税、解冻、升级会员」为由持续索要资金。",
        "script": "「跟着老师稳赚不赔」「这是内部打新额度」「账户盈利了，但要先交 20% 税」",
        "signals": "大额转出至个人账户；对手方多头收款；备注含导师、带单、充值；深夜操作",
        "loss_range": "10,000 - 500,000 元",
        "advice": "承诺保本高收益的均为诈骗。对「大额 + 首次对手方 + 投资话术」应转入人工核实。",
        "keywords": "投资 导师 带单 稳赚 内幕 打新 荐股 量化 收益翻倍 充值",
    },
    {
        "id": "C005",
        "title": "注销校园贷：影响征信的恐吓话术",
        "category": "校园贷",
        "scene": "冒充网贷平台客服，称学生在校期间注册的贷款账户未注销将影响征信，诱导其在多个平台借款后转入「清算账户」。",
        "script": "「不注销会影响你考公和征信」「我们在帮你做额度清零」「把钱转到清算账户就自动注销」",
        "signals": "青年学生客群；当日新开贷款；转账至陌生对公/个人账户；备注含注销、征信、清算",
        "loss_range": "5,000 - 100,000 元",
        "advice": "征信不会因未注销账户受损，任何要求转账「清算」的都是诈骗。",
        "keywords": "注销 校园贷 征信 助学 清算 额度 免息 分期",
    },
    {
        "id": "C006",
        "title": "两卡出租：出借银行卡赚「日结佣金」",
        "category": "两卡出租",
        "scene": "以「租卡走流水、日结 500」招募在校学生出借银行卡与手机卡，账户实为电诈资金过账通道，出借人涉嫌帮信罪。",
        "script": "「只是走个流水，不用你操作」「日结 500，做完就结」「带上银行卡和 U 盾过来」",
        "signals": "小额测试后大额进出；多账户汇入同一账户；资金停留时间极短；备注含跑分、过账、日结",
        "loss_range": "涉案金额 10 万 - 千万元（面临刑事风险）",
        "advice": "出租出借银行卡、手机卡可能构成帮助信息网络犯罪活动罪。银行侧应对快进快出账户实施只收不付。",
        "keywords": "租卡 借卡 跑分 过账 走流水 日结 银行卡 手机卡",
    },
    {
        "id": "C007",
        "title": "AI 换脸冒充熟人：视频「本人」也可能是假的",
        "category": "冒充熟人",
        "scene": "盗取社交账号后，用 AI 换脸与拟声技术视频通话，冒充同学、辅导员或亲属紧急借钱。",
        "script": "「我换号了，存一下」「急用，先帮我垫一下，明天就还」「在开会不方便接电话」",
        "signals": "新设备 + 新对手方 + 金额较大；拒绝语音核实；交易时段异常；备注含急用、垫付",
        "loss_range": "2,000 - 50,000 元",
        "advice": "涉及转账务必通过第二种渠道（电话/当面）核实。银行侧对「新设备 + 首次对手方 + 大额」提高验证强度。",
        "keywords": "换号 新号码 熟人 辅导员 领导 急用 垫付 视频",
    },
    {
        "id": "C008",
        "title": "虚假购物：低价尾款与私下扫码",
        "category": "虚假购物",
        "scene": "二手平台发布低价商品，引导加微信支付定金或尾款，收款后不发货；或以「尾款链接」诱导扫码支付。",
        "script": "「这个价格只在私下给你」「先付定金锁货」「扫这个码付尾款」",
        "signals": "小额多笔；备注含定金、尾款、代购；对手方为新开户个人账户；夜间交易",
        "loss_range": "200 - 20,000 元",
        "advice": "坚持平台内交易，不扫陌生人二维码。",
        "keywords": "低价 代购 尾款 定金 扫码 私聊 二手 私下交易",
    },
    {
        "id": "C009",
        "title": "境外高薪招工：包机票的「客服岗位」",
        "category": "境外招工",
        "scene": "以「月入过万、包机票食宿」招募青年出境从事「客服」，实际被控制从事电诈，护照被扣。",
        "script": "「月入三万起，包机票」「到那边有人接你」「先交个中介费」",
        "signals": "短期内集中大额转出；备注含中介费、保证金；对手方多头收款；青年客群异地操作",
        "loss_range": "中介费 5,000 - 50,000 元 + 人身安全风险",
        "advice": "警惕境外高薪招聘，务必核实用工主体资质。",
        "keywords": "高薪 境外 包机票 缅北 客服 月入过万 中介 保证金",
    },
    {
        "id": "C010",
        "title": "虚假兼职「培训费」：先交钱再派单",
        "category": "刷单返利",
        "scene": "以「线上兼职、培训后上岗」为名收取培训费、押金，收款后失联。",
        "script": "「交 399 培训费，学完直接派单」「押金做满 10 单退还」",
        "signals": "小额统一金额转账；对手方为个人账户；备注含培训费、押金；同一对手方集中收款",
        "loss_range": "199 - 3,000 元",
        "advice": "正规招聘不收费。对固定金额、集中收款的新账户应标记关注。",
        "keywords": "兼职 培训费 押金 派单 上岗 报名费",
    },
]


def _bigrams(text: str) -> set[str]:
    text = "".join(text.split())
    return {text[i : i + 2] for i in range(len(text) - 1)} or {text}


def _similarity(query: str, case: dict) -> float:
    q = _bigrams(query)
    doc = _bigrams(f"{case['title']}{case['scene']}{case['signals']}{case['keywords']}")
    inter = len(q & doc)
    jaccard = inter / (len(q) + len(doc) - inter) if q else 0.0
    kw_hit = sum(1 for kw in case["keywords"].split() if kw and kw in query)
    boost = min(0.45, 0.15 * kw_hit)
    return round(min(1.0, jaccard * 1.6 + boost), 3)


def search(query: str = "", limit: int = 6) -> list[dict]:
    rows = db.query("SELECT * FROM cases")
    if not query.strip():
        return rows[:limit]
    scored = [(c, _similarity(query, c)) for c in rows]
    scored = [x for x in scored if x[1] > 0.02]
    scored.sort(key=lambda x: -x[1])
    out = []
    for case, sim in scored[:limit]:
        out.append({**case, "similarity": sim})
    return out


def recommend_for(scenes: list[str], remark: str = "", limit: int = 2) -> list[dict]:
    """按命中场景推荐同款案例，用于拦截后的客户提示。"""
    if not scenes:
        return search(remark, limit)
    hits = [c for c in CASES if c["category"] in scenes]
    if not hits:
        return search(remark, limit)
    return [{**c, "similarity": 1.0} for c in hits[:limit]]
