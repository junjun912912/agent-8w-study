"""
agent/B17_22/struct_func_call.py — Task B19 Pydantic 结构化 FunctionCall 输出
========================================================================
功能：
    - FunctionCall / ToolCall / AgentResponse 三个 Pydantic Schema
    - FakeStructuredLLM：预设 JSON 字符串（模拟 LLM 返回）
    - call_llm_structured(query) → 强类型 Pydantic 对象
    - 格式稳定性：同一 query 连续调用输出完全一致
    - 错误处理：JSON 异常 / ValidationError → AgentResponse(success=False)

设计说明：
    - LangChain v1 / OpenAI Function Call 都是 JSON Schema 驱动
    - 本模块演示：LLM 输出 JSON → Pydantic model_validate_json 解析
    - 无真实 API Key，Fake LLM 预设稳定 JSON 输出
运行：uv run python agent/B17_22/struct_func_call.py --query "计算 15 * 7 + 23"
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, ValidationError


# ===========================================================================
# Step 1：Pydantic Schema 定义
# ===========================================================================

class FunctionCall(BaseModel):
    """单次 Function Call 结构化定义（OpenAI / LangChain 标准格式）。"""
    tool_name: str = Field(..., description="要调用的工具名", pattern=r'^[a-z_]+$')
    args: Dict[str, Any] = Field(default_factory=dict, description="工具参数字典")
    thought: str = Field(default="", description="Agent Thought（可选）")


class ToolCall(BaseModel):
    """多工具调用（支持 parallel tool use）。"""
    calls: List[FunctionCall] = Field(default_factory=list, description="工具调用列表")
    reasoning: str = Field(default="", description="LLM 思考链摘要")


class AgentResponse(BaseModel):
    """Agent 最终结构化输出（成功 / 失败两种路径）。"""
    success: bool = Field(..., description="是否成功生成")
    response_type: Literal["final_answer", "tool_call", "error"] = Field(..., description="响应类型")
    answer: Optional[str] = Field(default=None, description="最终回答文本")
    tool_call: Optional[FunctionCall] = Field(default=None, description="单次工具调用")
    tool_calls: Optional[List[FunctionCall]] = Field(default=None, description="并行多工具调用")
    error: Optional[str] = Field(default=None, description="错误信息")
    timestamp: str = Field(default="stable-iso-format", description="响应时间戳（格式稳定）")


# ===========================================================================
# Step 2：FakeStructuredLLM（稳定 JSON 输出）
# ===========================================================================
class FakeStructuredLLM:
    """模拟 LLM 的 JSON 输出。按 query 关键词匹配预设。"""

    # query 关键词 → 预设 JSON 字符串（稳定格式）
    _PRESETS: Dict[str, str] = {
        # 时间查询
        "time": json.dumps({
            "tool_name": "get_current_time",
            "args": {},
            "thought": "用户问时间，调用 get_current_time",
        }, ensure_ascii=False),
        "几点": json.dumps({
            "tool_name": "get_current_time",
            "args": {},
            "thought": "用户问现在几点，调用 get_current_time 获取当前时间",
        }, ensure_ascii=False),
        # 数学计算
        "calc": json.dumps({
            "tool_name": "calculate",
            "args": {"expression": "15 * 7 + 23"},
            "thought": "用户要求计算 15 * 7 + 23，用 calculate 工具",
        }, ensure_ascii=False),
        "计算": json.dumps({
            "tool_name": "calculate",
            "args": {"expression": "15 * 7 + 23"},
            "thought": "用户要计算数学表达式，调用 calculate",
        }, ensure_ascii=False),
        "15": json.dumps({
            "tool_name": "calculate",
            "args": {"expression": "15 * 7 + 23"},
            "thought": "计算表达式",
        }, ensure_ascii=False),
        # 天气
        "weather": json.dumps({
            "tool_name": "get_weather",
            "args": {"city": "北京"},
            "thought": "查天气用 get_weather",
        }, ensure_ascii=False),
        "天气": json.dumps({
            "tool_name": "get_weather",
            "args": {"city": "北京"},
            "thought": "查询北京天气",
        }, ensure_ascii=False),
        # 搜索
        "python": json.dumps({
            "tool_name": "search_knowledge",
            "args": {"keyword": "python"},
            "thought": "搜索 Python 相关知识",
        }, ensure_ascii=False),
        "rag": json.dumps({
            "tool_name": "search_knowledge",
            "args": {"keyword": "rag"},
            "thought": "搜索 RAG 技术",
        }, ensure_ascii=False),
    }

    _FALLBACK = json.dumps({
        "tool_name": "search_knowledge",
        "args": {"keyword": "agent"},
        "thought": "未命中特定工具，默认搜索 agent 知识",
    }, ensure_ascii=False)

    def generate_json(self, query: str, force_invalid: bool = False) -> str:
        """根据 query 返回稳定 JSON 字符串。

        Args:
            query: 用户问题
            force_invalid: True 时返回非法 JSON（用于错误路径测试）
        """
        if force_invalid:
            return "{ invalid json !!! not valid }"

        q = query.lower()
        for key, preset in self._PRESETS.items():
            if key in q or key in query:
                return preset

        return self._FALLBACK


# ===========================================================================
# Step 3：结构化解析层（JSON → Pydantic）
# ===========================================================================
def parse_function_call(json_str: str) -> FunctionCall:
    """把 JSON 字符串解析为 FunctionCall（强类型）。

    Args:
        json_str: Fake LLM 输出的 JSON

    Returns:
        FunctionCall 对象（合法 Pydantic）

    Raises:
        ValidationError: 字段缺失 / 类型不匹配
        json.JSONDecodeError: JSON 语法错误
    """
    # 用 model_validate_json（Pydantic v2 原生支持）
    return FunctionCall.model_validate_json(json_str)


def safe_parse(json_str: str) -> AgentResponse:
    """安全解析：捕获所有异常 → 返回 AgentResponse。

    Returns:
        AgentResponse（始终 success=True/False 都有）
    """
    try:
        fc = parse_function_call(json_str)
        return AgentResponse(
            success=True,
            response_type="tool_call",
            tool_call=fc,
            reasoning=f"Parsed FunctionCall: {fc.tool_name}",
        )
    except ValidationError as e:
        # Pydantic 校验失败（字段缺失 / 类型不对）
        return AgentResponse(
            success=False,
            response_type="error",
            error=f"Pydantic ValidationError: {len(e.errors())} 个字段不合法 — {e.errors()[0]['msg']}",
        )
    except json.JSONDecodeError as e:
        # JSON 语法错误
        return AgentResponse(
            success=False,
            response_type="error",
            error=f"JSONDecodeError: {e.msg} at position {e.pos}",
        )
    except Exception as e:
        return AgentResponse(
            success=False,
            response_type="error",
            error=f"Unexpected: {type(e).__name__}: {e}",
        )


# ===========================================================================
# Step 4：主入口 call_llm_structured
# ===========================================================================
def call_llm_structured(query: str, force_invalid: bool = False) -> AgentResponse:
    """完整链路：query → FakeLLM → JSON → Pydantic → AgentResponse。

    Args:
        query:          用户问题
        force_invalid:  True 时 FakeLLM 输出非法 JSON（测试错误路径）

    Returns:
        AgentResponse（始终合法 Pydantic 对象）
    """
    llm = FakeStructuredLLM()
    json_str = llm.generate_json(query, force_invalid=force_invalid)
    return safe_parse(json_str)


# ===========================================================================
# Step 5：CLI 入口
# ===========================================================================
def run_demo(query: str, force_invalid: bool = False) -> None:
    """完整演示：结构化调用 + 打印 Pydantic dump。"""
    print("=" * 60)
    print("  🧠 Task B19 Pydantic Structured FunctionCall Demo")
    print("=" * 60)
    print(f"\n  🧑 Query: {query}")

    result = call_llm_structured(query, force_invalid=force_invalid)

    print(f"\n  ✅ 返回合法 Pydantic 对象: {type(result).__name__}")
    print(f"  📋 success: {result.success}")
    print(f"  🏷️  response_type: {result.response_type}")
    print(f"  🕐 timestamp: {result.timestamp}")

    if result.success and result.tool_call:
        fc = result.tool_call
        print(f"\n  🔧 FunctionCall:")
        print(f"     tool_name: {fc.tool_name}")
        print(f"     args:      {json.dumps(fc.args, ensure_ascii=False)}")
        print(f"     thought:   {fc.thought}")

    if result.error:
        print(f"\n  ❌ Error: {result.error}")

    print(f"\n  📦 model_dump_json():")
    print(f"     {result.model_dump_json(indent=2)}")

    # 格式稳定性演示
    print(f"\n  🧪 格式稳定性（连续调用 3 次同一 query）:")
    for i in range(3):
        r = call_llm_structured(query)
        dump = r.model_dump_json()
        print(f"     #{i+1}: {dump[:90]}...")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Structured FunctionCall Demo")
    parser.add_argument("--query", default="现在几点了？",
                        help="用户问题")
    parser.add_argument("--force-invalid", action="store_true",
                        help="让 FakeLLM 输出非法 JSON（测试错误路径）")
    args = parser.parse_args()

    run_demo(args.query, args.force_invalid)
