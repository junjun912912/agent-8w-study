# fastapi
一句话：高性能 Python Web 接口框架，用于封装 RAG / Agent HTTP 服务。
- 入口：main.py，uvicorn 运行
- 规范：Pydantic 做入参校验，自动生成 /docs 接口文档
- 日志：统一接入 loguru，携带 trace_id
- 异步：优先 async 写法，避免阻塞 LLM、向量库调用
- 交付：每个接口配套 verify 脚本做自动化验证
- 配置：端口、模型地址全部从环境变量读取，禁止硬编码
