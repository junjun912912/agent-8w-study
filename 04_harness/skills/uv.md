# uv
一句话：Astral 的新一代 Python 包管理器，替代 pip + venv + pip-tools，本项目强制使用。
- 项目依赖：uv add xxx，由 uv 维护 pyproject.toml、uv.lock
- 虚拟环境：自动管理 .venv，执行统一 uv run xxx
- Python 版本：uv python list / install / pin，锁定 3.11
- 禁止：pip、conda、手动修改 uv.lock
- 初始化：uv init，同步：uv sync
