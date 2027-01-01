# Research Notes: 响应式评分接口迁移

## Decision 1: 移除 pass 观察模式
- Decision: 分析阶段一次性提交 5-8 名样本答案，不再构造“pass”对话。
- Rationale: 减少无效 token 与请求次数，提升准备阶段效率与稳定性。
- Alternatives considered: 保留 pass 模式（成本高、效率低）。

## Decision 2: 分析阶段 + 批量评分阶段迁移
- Decision: 分析阶段与批量评分阶段均切换到支持上下文复用的响应式接口。
- Rationale: 复用评分上下文，降低重复传输成本。
- Alternatives considered: 仅分析阶段迁移（复用收益不足）。

## Decision 3: 单作业固定 session，允许分批评分
- Decision: 每个作业绑定一个评分 session，允许分批评分（3-5 人/批）。
- Rationale: 保持评分一致性并控制单次负载。
- Alternatives considered: 单次覆盖全部学生（风险高、易超限）。

## Decision 4: 评分标准与样本分数解耦保存
- Decision: 评分标准与样本分数独立保存，失败不互相影响。
- Rationale: 避免样本分数异常导致评分标准丢失。
- Alternatives considered: 绑定保存（易整体失败）。
