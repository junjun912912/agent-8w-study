# 02_spec.md | 全局技术规约 Spec
> Vibe Step3，所有Task必须遵守，作为验收基准

## 1. 包管理规范
✅ 统一使用uv；所有新增依赖输出 `uv add xxx`
❌ 禁止pip、pip install、conda
✅ pyproject.toml、uv.lock由uv维护，不手动改写
✅ 所有脚本统一执行入口：`uv run xxx.py`

## 2. 代码文件规范
1. 每个业务脚本，配套独立验证脚本，命名 `verify_*.py`
2. 密钥统一读取项目根目录`.env`，使用python-dotenv加载；禁止硬编码KEY
3. 所有文件头部增加简短注释，函数必须有docstring
4. 禁止 `# 此处省略xxx代码`，代码必须完整可运行
5. 日志统一使用loguru，统一日志格式，携带trace_id
6. Agent接收外部用户输入时，必须包含基础输入清洗、prompt注入防护逻辑

## 3. 环境文件规范
- `.env.example`：提交git，占位变量，无真实密钥
- `.env.local`：本地私有，加入gitignore，存放真实密钥
- 所有docker compose从环境变量读取配置，不写死参数

## 4. 测试 & 验收规范（TDD红绿模式）
1. 实现前，先交付verify验证脚本（红测，预期失败）
2. 交付最小实现代码，直至verify脚本全部pass（绿）
3. 验证输出必须是确定性判定：True / False，不能模糊描述

## 5. Docker Compose规范
- 每个模块独立compose yaml，命名 `docker-compose-weekXX.yml`
- 容器内部同样使用uv同步依赖
- 外部端口不写死，优先通过env变量注入

## 6. Git规范
- 每个Task通过验证后commit
- commit message模板：`feat(weekXX/taskID): 简要描述功能`
- 不提交：.venv、*.sqlite、向量库持久化数据、.env.local、缓存目录
- chroma、milvus本地数据、sqlite数据库、缓存文件全部禁止提交git

## 7. Trae编码边界规约
1. 当前Task范围之外的代码，一律禁止生成
2. 收到超出边界的生成请求，触发Hook阻断（退出码=2）
3. 会话中断续写：仅补全指定文件、指定位置，不重写全量文件
