## 04_harness/context_strategy.md
```markdown
# context_strategy.md｜上下文工程策略
> Harness四件套第三条：Context是注意力预算，不是仓库全量代码

## 核心原则
不要把全部代码库塞进同一个上下文窗口，防止长会话幻觉、混淆、溢出。
采用「常驻技能摘要 + 按需加载源码 + 子代理隔离」

### 1. Skills常驻目录 harness/skills
技能文件只写【名称 + 一句话描述】，**不带完整源码**
示例：
