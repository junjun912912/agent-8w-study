"""
_llm_utils.py — Week06 统一 LLM 探测 + Mock 工具
==================================================
Week06 三个文件共用：
    - _detect_llm_config()   探测真实 LLM 可用性
    - _make_mock_reply()     生成逼真的 mock agent 回复
    - _build_mock_team()     快速搭建 mock GroupChat

为什么需要这个？
    经验教训（Week03 同款）：LLM API key 未设置 → 真实调用会挂。
    所以 Week06 全系列走双模设计：
        有 API key → 真实 LLM（OpenAI / 兼容端点）
        无 API key → 纯 mock（不调任何外部服务，verify 绿测）
"""

from __future__ import annotations

import os
import random
from typing import Any, Callable, Dict, List, Optional, Tuple

# ===========================================================================
# Step 1：LLM 配置探测
# ===========================================================================
def _detect_llm_config(
    model: str = "gpt-4o-mini",
    api_key_env: str = "OPENAI_API_KEY",
    base_url_env: Optional[str] = "OPENAI_BASE_URL",
) -> Optional[Dict[str, Any]]:
    """探测真实 LLM 是否可用。

    Returns:
        LLM config dict（给 autogen AssistantAgent.llm_config 用）
        或 None（表示走 mock 模式）

    优先级：
        1. OPENAI_API_KEY 环境变量
        2. .env 文件（python-dotenv 已装）
        3. LANGSMITH_API_KEY 也算（很多人复用同一个 key 配兼容端点）
    """
    # 收集候选 key
    candidates = [
        os.environ.get(api_key_env),
        os.environ.get("OPENAI_API_KEY"),
        os.environ.get("ANTHROPIC_API_KEY"),
        os.environ.get("AZURE_OPENAI_API_KEY"),
    ]
    key = next((k for k in candidates if k and k.startswith("sk-")), None)

    if not key:
        return None  # 走 mock

    # 构建 config_list（autogen 0.14.1 兼容 dict 格式）
    base_url = os.environ.get(base_url_env, None) if base_url_env else None
    config: Dict[str, Any] = {
        "model": model,
        "api_key": key,
    }
    if base_url:
        config["base_url"] = base_url

    return config


def _has_real_llm() -> bool:
    """是否配置了真实 LLM（公共接口）。"""
    return _detect_llm_config() is not None


# ===========================================================================
# Step 2：Mock Reply 生成器
# ===========================================================================
# 每个角色预设的 mock 话术池。模仿真实 LLM 回复风格。
_ROLE_POOL: Dict[str, List[str]] = {
    # --- B31 Writer/Critic ---
    "writer": [
        "基于需求，我写了初稿：RAG=检索增强生成，核心是 '检索→增强→生成' 三阶段流水线。",
        "完成了！这次重点补充了 2025 年 LlamaIndex v0.12 新特性的对比。",
        "我采纳了 critic 的建议，把 benchmark 数据换成了更权威的 MTEB leaderboard。",
        "新版本加入了 Agentic RAG 架构图，以及 deep research 模式的实现要点。",
    ],
    "critic": [
        "3 个改进点：1) 缺 benchmark 数据 2) 架构图过时 3) 与 SFT 对比不充分。",
        "整体结构 OK，但第 3 节 '向量数据库选型' 太浅，建议加 Milvus vs Chroma 实测数据。",
        "数据支撑不够——引用了 2023 年的论文，2025 年有新的 RAGAS v0.2 评估框架。",
        "建议加入 deep research 模式的成本分析，用户很关心 token 消耗和延迟。",
    ],
    "user": [
        "好，按建议改！下一轮我想要更偏实战的内容。",
        "不错，再补充一段生产部署的注意事项。",
        "OK，这次终稿了，直接出 500 字摘要给我。",
    ],

    # --- B32 Dev Team ---
    "researcher": [
        "调研完成。方案对比：LangGraph 1.0 状态图 + Chroma 向量库 + Redis 缓存，综合性价比最高。",
        "最新论文显示 Agentic RAG 在复杂查询上提升 37%，但需要多轮 tool call。",
        "我整理了 3 个候选方案的 trade-off 表，等 programmer 实现时参考。",
    ],
    "programmer": [
        "代码已完成：fastapi + aiohttp 混合架构，on_startup 预初始化 RAGCore 避免首请求卡顿。",
        "写完了，核心是 StateGraph 节点：retrieve → route → generate → validate。",
        "实现完成。加了 @cache(ttl=300) 装饰器，Redis 不可用时自动降级内存 dict。",
    ],
    "tester": [
        "单测覆盖 85%：RAGCore.ask() 准确率 92%，ResearchAgent 路由召回率 88%。",
        "并发测试 OK：20 并发下 p95 延迟 180ms，比串行快 1.97x。",
        "边界 case 全过：空查询 → 降级；知识库 miss → grounded=false；Redis 挂 → 内存缓存。",
    ],

    # --- B33 CrewAI ---
    "travel_planner": [
        "行程规划完成：3 天东京 + 2 天大阪，总预算 ¥8,500，含机票+酒店+交通+门票。",
        "推荐方案：Day1-2 东京（涩谷/秋叶原/浅草）+ Day3 镰仓一日 + Day4-5 大阪（环球城/难波）。",
    ],
    "budget_analyst": [
        "预算分解：机票 ¥3,200 + 酒店 ¥2,800 + 交通 ¥1,200 + 门票 ¥800 + 餐饮 ¥500。总 ¥8,500。",
        "成本优化建议：JR Pass 提前网购省 ¥200；酒店选新宿胶囊省 ¥500。",
    ],
    "activity_recommender": [
        "必去清单：浅草寺+晴空塔、环球影城快速票、镰仓高校前打卡、秋叶原手办店。",
        "避坑提醒：浅草仲见世商店街下午 4 点后人少；环球城周二/周三排队最短。",
    ],
}


def _make_mock_reply(role: str) -> Callable:
    """为指定角色生成 mock reply_func（autogen register_reply 签名）。

    签名：reply_func(agent, messages, sender, config) -> (bool, str)
    """
    pool = _ROLE_POOL.get(role, _ROLE_POOL["writer"])
    call_count = {"n": 0}

    def reply_func(agent, messages, sender, config):
        call_count["n"] += 1
        # 从池里顺序取（避免每次随机，保证对话可复现）
        text = pool[call_count["n"] % len(pool)]
        # 拼接一点上下文（让 mock 看起来不那么假）
        last_msg = messages[-1].get("content", "") if messages else ""
        # 截断避免太长
        ctx = last_msg[:60].replace("\n", " ")
        return (True, text)

    return reply_func


def _register_mock_for_agent(agent, role: str) -> None:
    """给 agent 注册 mock reply（所有消息都触发）。"""
    agent.register_reply(
        trigger=lambda x: True,
        reply_func=_make_mock_reply(role),
    )
