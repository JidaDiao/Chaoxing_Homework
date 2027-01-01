# Research: LLM 批改流程重构（无 pass）

## Decision 1

**Decision**: 准备阶段单次输出 `grading_standard` 与样本 `student_scores`，取消 pass 观察阶段  
**Rationale**: 简化流程并保证评分标准与样本评分在同一上下文生成，便于复用  
**Alternatives considered**: 保留 pass 观察模式并分两步生成标准

## Decision 2

**Decision**: 同时支持 Responses 与 Chat Completions，两条链路按上下文长度与能力切换  
**Rationale**: 兼容不同模型能力与上下文限制，降低因上下文不足导致失败的概率  
**Alternatives considered**: 仅保留单一链路（Responses 或 Completions）

## Decision 3

**Decision**: 解析失败或字段缺失时重试，超限后回退到独立请求评分并复用既有 `grading_standard`  
**Rationale**: 兼顾稳定性与一致性，避免重复生成评分标准带来的偏移  
**Alternatives considered**: 解析失败直接终止或重新生成评分标准

## Decision 4

**Decision**: 输出严格 JSON，`student_scores` 键严格复用输入学生标识，条目仅允许 `score` 与 `scoring_criteria`  
**Rationale**: 保证后续解析与入库稳定，减少结构漂移风险  
**Alternatives considered**: 允许字段扩展或模糊键名映射

## Decision 5

**Decision**: 批量评分空输入返回 `{ "student_scores": {} }` 并视为成功  
**Rationale**: 便于流水线处理与幂等执行，避免无意义失败  
**Alternatives considered**: 空输入直接报错或跳过无结果
