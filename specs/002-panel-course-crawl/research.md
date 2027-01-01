# Phase 0 Research: Panel Course Crawl Flow

## Decision 1: Reuse existing web_panel FastAPI stack

- **Decision**: 扩展现有 `web_panel` FastAPI 路由、服务与数据模型完成新功能。
- **Rationale**: 已有鉴权、数据库与任务管理基础设施，能降低改动面与上线风险。
- **Alternatives considered**: 新建独立服务或脚本入口（被拒绝，重复建设、运维成本高）。

## Decision 2: Local SQLite persistence

- **Decision**: 继续使用 `web_panel.db`（SQLite + SQLAlchemy）存储会话、课程、作业与爬取结果。
- **Rationale**: 单管理员 + 单机部署要求，简单可靠且符合已选持久化策略。
- **Alternatives considered**: 远程数据库或多实例共享存储（被拒绝，超出当前范围）。

## Decision 3: Use existing Playwright login flow

- **Decision**: 复用 `crawler/` 的 Playwright 登录能力，新增 QR 图像提取与课程/班级/作业列表抓取。
- **Rationale**: 已有登录稳定性与页面适配逻辑，减少重复实现。
- **Alternatives considered**: 纯 HTTP 抓取或第三方接口（被拒绝，可靠性不足）。

## Decision 4: Session cookie storage

- **Decision**: 学习通登录 Cookie 以 JSON 形式存入本地数据库，记录更新时间与有效状态。
- **Rationale**: 保持会话复用能力，满足单机使用场景。
- **Alternatives considered**: 仅内存保存（重启失效，影响体验）。

## Decision 5: Crawl job orchestration

- **Decision**: 单任务串行调度，作业级别状态跟踪，失败自动重试最多 3 次并支持断点继续。
- **Rationale**: 符合现有资源约束与单机部署，减少冲突与重复抓取。
- **Alternatives considered**: 并发多任务或外部队列（被拒绝，复杂度高）。
