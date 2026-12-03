# 06_local_env_guide.md 本地环境与Github推送指南
> 前置：你已经装好 uv，已有本地Python，已有Github账号，有历史存量项目
> 本项目优先WSL2/Mac/Linux；原生Windows uv、docker compose会有路径坑
## 1. 查看本地 Python / uv 版本命令（终端执行）
```bash
# 查看系统python版本
python --version
# 或者
python3 --version

# uv自带的python版本查看（重点！uv会自带管理python，优先看这个）
uv python list

# 查看uv自身版本
uv --version
