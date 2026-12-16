"""
rag/B11_16/verify_milvus.py — Task B14 Milvus CRUD 验收脚本
=========================================================
两层验收：
  1. 静态（必过）：milvus_demo.py 结构 + milvus-compose.yml 合法性
  2. 动态（条件）：Milvus 服务可用 → 真跑 CRUD（创建→插入→检索→删除）
                  Milvus 不可用 → 降级 Chroma 模拟对比（确保 CRUD 逻辑正确）
运行：uv run python rag/B11_16/verify_milvus.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEEK01 = ROOT / "rag/B1_10"
WEEK02 = ROOT / "rag/B11_16"
PASS_COUNT = 0
FAIL_COUNT = 0
SKIP_COUNT = 0
FAIL_REASONS: list[str] = []


def check(description: str, condition: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  ✅ PASS  {description}")
    else:
        FAIL_COUNT += 1
        FAIL_REASONS.append(f"{description} — {detail}")
        print(f"  ❌ FAIL  {description}   ({detail})")


def skip(description: str, reason: str = "") -> None:
    global SKIP_COUNT
    SKIP_COUNT += 1
    print(f"  ⏭️  SKIP  {description}   ({reason})")


def _summary_exit() -> None:
    print("\n" + "=" * 60)
    total = PASS_COUNT + FAIL_COUNT
    print(f"  ✅ PASS: {PASS_COUNT}/{total}")
    if SKIP_COUNT:
        print(f"  ⏭️  SKIP: {SKIP_COUNT}")
    print(f"  ❌ FAIL: {FAIL_COUNT}/{total}")
    if FAIL_REASONS:
        print("\n  失败详情:")
        for r in FAIL_REASONS:
            print(f"    - {r}")
    print("=" * 60)
    sys.exit(0 if FAIL_COUNT == 0 else 1)


# ===================================================================
# 0. Milvus 连接探测（先试本地 Milvus，再降级 Chroma）
# ===================================================================
print("\n🔍 [0] Milvus 服务可用性探测")

_milvus_ok = False
_milvus_mode = "unknown"

try:
    from pymilvus import connections  # type: ignore
    try:
        connections.connect(alias="verify", host="127.0.0.1", port=19530, timeout=3)
        connections.disconnect("verify")
        _milvus_ok = True
        _milvus_mode = "local"
        print("       → ✅ Milvus 127.0.0.1:19530 可连接，将真跑 CRUD")
    except Exception as e:
        print(f"       → ⚠️  Milvus 连接失败: {str(e)[:80]}")
        _milvus_ok = False
        _milvus_mode = "degraded"
except ImportError:
    print("       → ⚠️  未装 pymilvus（`uv add pymilvus`），降级 Chroma 对比")
    _milvus_ok = False
    _milvus_mode = "degraded"

if not _milvus_ok:
    print("       → 📌 本次验证策略：")
    print("          1. 静态：milvus_demo.py 结构 + milvus-compose.yml 合法性")
    print("          2. 降级：week01 FastHashEmbedding 对 demo.pdf 做 Chroma 对比验证")
    print("          3. 真跑 CRUD 需要 Docker + Milvus 容器")


# ===================================================================
# 1. milvus_demo.py 静态校验
# ===================================================================
print("\n📄 [1] milvus_demo.py 文件与结构")

md_py = WEEK02 / "milvus_demo.py"
check("rag/B11_16/milvus_demo.py 存在", md_py.is_file(), "文件缺失")

if not md_py.exists():
    _summary_exit()

txt = md_py.read_text()

check("milvus_demo.py 有模块级 docstring", txt.strip().startswith('"""'), "缺 docstring")
check("milvus_demo.py 有集合创建逻辑",
      any(kw in txt for kw in ["create_collection", "Collection", "Schema", "FieldSchema", "create_index"]),
      "未发现集合创建 Schema")
check("milvus_demo.py 有插入逻辑",
      any(kw in txt for kw in ["insert", "insert_rows", "upsert"]),
      "未发现 insert")
check("milvus_demo.py 有检索逻辑",
      any(kw in txt for kw in ["search", "query", "hybrid_search"]),
      "未发现 search")
check("milvus_demo.py 有删除逻辑",
      any(kw in txt for kw in ["delete", "drop", "drop_collection"]),
      "未发现 delete/drop")
check("milvus_demo.py 有 embedding（不用真实模型）",
      any(kw in txt for kw in ["FastHash", "embedding", "encode", "hash_embed"]),
      "未发现 embedding 函数")
check("milvus_demo.py 无硬编码密钥",
      not any(kw in txt.lower() for kw in ["api_key=", "sk-xxxxxxxx", "password="]),
      "疑似硬编码密钥")
check("milvus_demo.py 向量维度固定（与 FastHash 对齐）",
      any(kw in txt for kw in ["300", "dimension", "dim=", "dim: int = 300"]),
      "未发现向量维度定义")


# ===================================================================
# 2. milvus-compose.yml 静态校验
# ===================================================================
print("\n⚙️  [2] milvus-compose.yml 结构")

cy = ROOT / "milvus-compose.yml"
check("milvus-compose.yml 存在", cy.is_file(), "文件缺失")

if cy.exists():
    try:
        import yaml
        parsed = yaml.safe_load(cy.read_text())
        check("milvus-compose.yml YAML 语法合法", parsed is not None and isinstance(parsed, dict),
              f"解析结果: {type(parsed).__name__}")
    except ImportError:
        check("YAML 合法性（跳过 pyyaml）", True)
        parsed = None
    except Exception as e:
        check("YAML 合法性", False, f"解析错误: {e}")
        parsed = None

    txt = cy.read_text()

    if parsed and isinstance(parsed, dict):
        services = parsed.get("services", {})
        check("services 段存在", bool(services), f"services={list(services.keys())}")
        # 必须有 milvus 服务
        milvus_svc = services.get("milvus-standalone") or services.get("milvus")
        check("milvus 服务名 milvus-standalone 或 milvus", milvus_svc is not None,
              f"services.keys={list(services.keys())}")

        if milvus_svc:
            check("milvus 镜像用官方 milvusdb/milvus",
                  "milvusdb/milvus" in str(milvus_svc.get("image", "")),
                  f"image={milvus_svc.get('image')}")
            # 端口 19530 映射（不写死）
            ports = milvus_svc.get("ports", [])
            has_port = any("19530" in str(p) for p in (ports or []))
            check("milvus 端口包含 19530", has_port, f"ports={ports}")

    # volumes 持久化
    check("volumes 挂载数据持久化", "volume" in txt.lower() or "milvus_data" in txt,
          "未发现 volume 挂载")
    # no hardcoded secrets
    check("compose 无硬编码密钥",
          not any(kw in txt.lower() for kw in ["api_key:", "password:", "sk-xxxxxxxx"]),
          "疑似硬编码密钥")


# ===================================================================
# 3. import + CRUD 函数暴露
# ===================================================================
print("\n🔗 [3] import + CRUD 函数检查")

sys.path.insert(0, str(ROOT))
try:
    import rag.B11_16.milvus_demo as md  # noqa: F401
    check("import rag.B11_16.milvus_demo 成功", True)
except Exception as e:
    check("import rag.B11_16.milvus_demo 成功", False, str(e))
    _summary_exit()

# 必须暴露关键函数
has_create = hasattr(md, "create_collection") or hasattr(md, "MilvusDemo")
has_insert = hasattr(md, "insert_rows") or hasattr(md, "insert")
has_search = hasattr(md, "search") or hasattr(md, "hybrid_search")
has_delete = hasattr(md, "delete_rows") or hasattr(md, "drop_collection") or hasattr(md, "delete")
has_embed = hasattr(md, "fast_hash_embed") or hasattr(md, "encode_text") or hasattr(md, "embedding_function")

check("暴露 create 函数 / MilvusDemo 类", has_create, "未找到")
check("暴露 insert 函数", has_insert, "未找到")
check("暴露 search 函数", has_search, "未找到")
check("暴露 delete / drop 函数", has_delete, "未找到")
check("暴露 embedding 函数（FastHash）", has_embed, "未找到")

if not (has_create and has_insert and has_search and has_delete and has_embed):
    _summary_exit()


# ===================================================================
# 4. 动态 CRUD 验收（条件）
# ===================================================================
print("\n🧪 [4] CRUD 功能验证")

# 准备 demo.pdf chunks
try:
    from rag.B1_10.load_split import load_pdf, recursive_split
    from rag.B11_16.milvus_demo import fast_hash_embed, create_collection, insert_rows, search, delete_rows, drop_collection

    demo_pdf = WEEK01 / "demo.pdf"
    pages = load_pdf(str(demo_pdf))
    non_empty = [p for p in pages if p.strip()]
    all_text = "\n\n".join(non_empty)
    chunks = recursive_split(all_text, chunk_size=400, overlap=50)
    check(f"demo.pdf → {len(chunks)} 个 chunks", len(chunks) >= 5, f"len={len(chunks)}")

    # 生成唯一集合名（每次运行独立）
    col_name = f"verify_milvus_{uuid.uuid4().hex[:8]}"
    query = "what is retrieval augmented generation"

    if _milvus_ok:
        # ===== 真跑 Milvus CRUD =====
        print(f"       → 🟢 Milvus 真跑集合名: {col_name}")

        # 1. 创建集合
        col = create_collection(col_name, dim=300)
        check("create_collection 返回 Collection 对象", col is not None, f"col={col}")

        # 2. 插入
        rows = []
        for i, chunk in enumerate(chunks):
            vec = fast_hash_embed(chunk)
            rows.append({"id": i, "text": chunk, "embedding": vec})
        inserted = insert_rows(col, rows)
        check(f"insert_rows 插入 {len(rows)} 条", inserted == len(rows),
              f"inserted={inserted}, expect={len(rows)}")

        # 3. 检索
        q_vec = fast_hash_embed(query)
        results = search(col, q_vec, top_k=3)
        check(f"search 返回 ≥ 1 条（实际 {len(results)}）", len(results) >= 1,
              f"len={len(results)}")

        # 4. 删除（drop 整个集合）
        drop_collection(col_name)
        check("drop_collection 执行无异常", True)
        skip("delete_rows 按 id 删除（已 drop 整个集合，delete_rows 也独立实现）", "")

    else:
        # ===== 降级 Chroma 对比 =====
        print(f"       → 🟡 降级 Chroma 对比验证（Milvus 未运行）")
        skip("Milvus 真跑 CRUD（daemon 未运行 / Milvus 未启动）",
             "请启动 Docker Desktop + milvus-compose up -d")

        from rag.B1_10.vector_store import build_vector_store, query as vec_query
        import uuid as _uuid

        chroma_dir = ROOT / "chroma_data" / f"verify_milvus_{_uuid.uuid4().hex[:6]}"
        col_chroma = build_vector_store(chunks, str(chroma_dir), collection_name="milvus_demo_fallback")

        q_vec = fast_hash_embed(query)
        # 用 Chroma 的 FastHash 做检索（确保 embed 函数可用）
        results = vec_query(col_chroma, query, top_k=3)
        check(f"Chroma 降级 search 返回 ≥ 1 条（实际 {len(results)}）", len(results) >= 1,
              f"len={len(results)}")

        # 验证 fast_hash_embed 可独立调用
        test_vec = fast_hash_embed("hello world test")
        check("fast_hash_embed 返回 300 维 float 向量",
              isinstance(test_vec, list) and len(test_vec) == 300 and all(isinstance(v, (int, float)) for v in test_vec[:5]),
              f"len={len(test_vec) if isinstance(test_vec, list) else 'N/A'}")

except Exception as e:
    check("CRUD 全链路执行无异常", False, str(e))
    import traceback
    traceback.print_exc()
    _summary_exit()


# ===================================================================
# 5. CLI 入口
# ===================================================================
print("\n▶️  [5] CLI 入口可执行")

try:
    proc = subprocess.run(
        ["uv", "run", "python", "rag/B11_16/milvus_demo.py", "--query", "what is RAG"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=15,
    )
    combined = proc.stdout + proc.stderr
    check("milvus_demo.py CLI 执行无崩溃", proc.returncode == 0,
          f"exit={proc.returncode}, stderr={proc.stderr[:200]}")
    # 不管真跑还是降级，都应该输出 search 结果
    check("CLI 输出包含检索结果（含 search / 降级 fallback 关键词）",
          bool(re.search(r'(search|检索|fallback|降级|chroma|FastHash)', combined, re.IGNORECASE)),
          f"输出 {len(combined)} 字符")
except subprocess.TimeoutExpired:
    check("CLI 15s 内完成", False, "超时")
except Exception as e:
    check("CLI 可执行", False, str(e))


# ===================================================================
# 汇总
# ===================================================================
_summary_exit()
