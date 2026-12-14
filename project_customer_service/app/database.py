"""
database.py — SQLite 产品知识库 + FAQ
========================================
设计：数据库优先，RAG 兜底。
    1. exact Q&A 表（高频标准问题 → 标准答案）
    2. product_info 表（产品结构化信息 → 支持关键词模糊匹配）
    3. 初始化 seed 数据（可直接跑，无需额外 fixture）
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import List, Dict, Optional, Any
from loguru import logger


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "support.db"


# ===========================================================================
# 1. Schema + Seed
# ===========================================================================
_SCHEMA = """
CREATE TABLE IF NOT EXISTS faq (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    question  TEXT NOT NULL UNIQUE,
    answer    TEXT NOT NULL,
    keywords  TEXT,                    -- 逗号分隔关键词，用于模糊匹配
    hits      INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS product_info (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product    TEXT NOT NULL,          -- 产品名
    attribute  TEXT NOT NULL,          -- 属性：price / spec / warranty / ...
    value      TEXT NOT NULL,          -- 具体值
    keywords   TEXT
);

CREATE INDEX IF NOT EXISTS idx_faq_keywords ON faq(keywords);
CREATE INDEX IF NOT EXISTS idx_product_prod ON product_info(product);
"""

_SEED_FAQ = [
    # (question, answer, keywords)
    ("你们的退换货政策是什么？",
     "7 天无理由退换（签收日起）。已拆封产品退 90% 款；未拆封全额退款。运费客户承担。",
     "退换货,退款,退货,换,policy,return"),
    ("发票怎么开？",
     "下单时备注抬头 + 税号，随订单寄纸质发票；已发货订单请联系客服补开电子发票。",
     "发票,invoice,税号,抬头,电子发票"),
    ("产品保修多久？",
     "整机 1 年保修，核心部件（引擎/主板）3 年。人为损坏/私拆不在保修范围。",
     "保修,warranty,质保,维修,多久"),
    ("发货到哪？多久能到？",
     "中国大陆全境 3-5 天；港澳台 5-10 天；海外需联系客服确认。默认顺丰。",
     "发货,shipping,快递,多久,到,顺丰,时间"),
    ("会员有什么优惠？",
     "银卡 95 折 / 金卡 9 折 / 钻石 85 折 + 生日月双倍积分 + 专属客服通道。",
     "会员,VIP,打折,折扣,积分,银卡,金卡,钻石"),
    ("如何成为分销商？",
     "年采购 ≥ 50 万可申请分销资格，享受 7 折拿货 + 专属培训 + 市场物料支持。",
     "分销商,代理,经销,合作,批发,B2B"),
    ("支持哪些支付方式？",
     "微信 / 支付宝 / 银联 / 对公转账。对公转账需提前申请，到账后 24h 内发货。",
     "支付,付款,wechat,alipay,对公,转账"),
]

_SEED_PRODUCT = [
    # (product, attribute, value, keywords)
    ("智能扫地机器人 Pro", "price", "¥2,999", "价格,多少钱,cost,price"),
    ("智能扫地机器人 Pro", "spec", "LDS 激光导航 / 5000Pa 吸力 / 扫拖一体 / App 控制", "参数,规格,功能,features,spec"),
    ("智能扫地机器人 Pro", "warranty", "整机 1 年，激光模组 3 年", "保修,质保,warranty"),
    ("智能扫地机器人 Pro", "weight", "3.2 kg", "重量,weight"),
    ("智能扫地机器人 Lite", "price", "¥1,299", "价格,多少钱"),
    ("智能扫地机器人 Lite", "spec", "陀螺仪导航 / 3000Pa 吸力 / 扫拖一体", "参数,规格"),
    ("智能扫地机器人 Lite", "warranty", "整机 1 年", "保修,质保"),
]


# ===========================================================================
# 2. Database 类
# ===========================================================================
class KnowledgeDB:
    """SQLite 知识库：提供 exact FAQ + 关键词模糊匹配 + 结构化产品信息查询。"""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_if_empty()
        logger.info(f"KnowledgeDB 初始化完成 @ {self.db_path}")

    # ---- 上下文管理 ----
    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- schema + seed ----
    def _init_schema(self):
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _seed_if_empty(self):
        with self._connect() as conn:
            cur = conn.execute("SELECT COUNT(*) AS c FROM faq")
            if cur.fetchone()["c"] == 0:
                conn.executemany(
                    "INSERT INTO faq (question, answer, keywords) VALUES (?, ?, ?)",
                    _SEED_FAQ,
                )
                logger.info(f"已 seed {len(_SEED_FAQ)} 条 FAQ")
            cur = conn.execute("SELECT COUNT(*) AS c FROM product_info")
            if cur.fetchone()["c"] == 0:
                conn.executemany(
                    "INSERT INTO product_info (product, attribute, value, keywords) VALUES (?, ?, ?, ?)",
                    _SEED_PRODUCT,
                )
                logger.info(f"已 seed {len(_SEED_PRODUCT)} 条产品信息")

    # ---- Query：exact FAQ ----
    def lookup_exact(self, question: str) -> Optional[Dict[str, Any]]:
        """完全匹配 FAQ 表。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM faq WHERE question = ?", (question,)
            ).fetchone()
            if row:
                conn.execute("UPDATE faq SET hits = hits + 1 WHERE id = ?", (row["id"],))
                logger.debug(f"DB exact hit: {question[:30]}...")
                return dict(row)
        return None

    # ---- Query：keyword fuzzy ----
    def lookup_by_keywords(self, question: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """把用户问题拆成中文 2-gram + 停用词过滤，匹配 faq.keywords / question / answer。"""
        # 中文停用词（不参与匹配）
        _STOP = {"我", "你", "他", "的", "了", "吗", "呢", "啊", "是", "在", "有",
                 "和", "与", "或", "不", "也", "都", "就", "还", "要", "会", "能",
                 "可以", "请问", "怎么", "如何", "什么", "哪些", "那个", "这个",
                 "一下", "吗", "？", "?", "！", "!", "。", ",", "，", ".", "到",
                 "上", "下", "里", "外", "给", "让", "使"}
        # 先去掉标点和停用词，然后 2-gram 滑动窗口
        text = question.replace("？", "").replace("?", "").replace("，", "").replace(",", "")
        # 同时保留英文/数字 token
        tokens: List[str] = []
        # 按非中文字符分割，分段处理
        import re as _re
        segments = _re.split(r"[^\u4e00-\u9fff]+", text)
        for seg in segments:
            if not seg:
                continue
            if any(c < "\u4e00" or c > "\u9fff" for c in seg):
                # 英文/数字段，直接当 1 个 token
                if len(seg) > 1:
                    tokens.append(seg.lower())
            else:
                # 中文段：2-gram 滑动窗口 + 单字（过滤停用词）
                for i in range(len(seg)):
                    if seg[i] not in _STOP:
                        tokens.append(seg[i])
                for i in range(len(seg) - 1):
                    bigram = seg[i:i+2]
                    if bigram not in _STOP and not all(c in _STOP for c in bigram):
                        tokens.append(bigram)

        # 去重
        seen = set()
        tokens = [t for t in tokens if not (t in seen or seen.add(t))]
        if not tokens:
            return []

        results: List[Dict[str, Any]] = []
        with self._connect() as conn:
            scored: Dict[int, Tuple[float, Dict[str, Any]]] = {}
            for t in tokens:
                # 匹配 keywords / question / answer
                for col in ["keywords", "question", "answer"]:
                    rows = conn.execute(
                        f"SELECT * FROM faq WHERE {col} LIKE ?",
                        (f"%{t}%",),
                    ).fetchall()
                    for r in rows:
                        d = dict(r)
                        fid = d["id"]
                        score = scored.get(fid, (0.0, d))[0]
                        # keywords 列命中权重最高
                        w = 3.0 if col == "keywords" else (1.5 if col == "question" else 0.5)
                        new_score = score + w
                        d["match_token"] = t
                        d["match_score"] = new_score
                        scored[fid] = (new_score, d)

            sorted_faqs = sorted(scored.values(), key=lambda x: -x[0])
            for _, d in sorted_faqs[:top_k]:
                results.append(d)

        logger.debug(f"DB keyword hit: tokens({len(tokens)})={tokens[:6]} → {len(results)} results")
        return results

    # ---- Query：product info ----
    def lookup_product(self, product: str, attribute: Optional[str] = None) -> List[Dict[str, Any]]:
        """查产品结构化属性。"""
        with self._connect() as conn:
            sql = "SELECT * FROM product_info WHERE product LIKE ?"
            params: List[Any] = [f"%{product}%"]
            if attribute:
                sql += " AND attribute LIKE ?"
                params.append(f"%{attribute}%")
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]


# ===========================================================================
# 3. 便捷函数
# ===========================================================================
def check_db_available() -> bool:
    """探测 SQLite 可用。"""
    try:
        db = KnowledgeDB()
        return True
    except Exception as e:
        logger.warning(f"SQLite 不可用: {e}")
        return False
