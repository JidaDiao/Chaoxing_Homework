# Feature Specification: LLM 批改流程重构（无 pass）

**Feature Branch**: `001-refactor-llm-io`  
**Created**: 2026-01-22  
**Status**: Draft  
**Input**: User description: "完成doc/llm_refactor_plan.md描述的功能，删除pass模式的提示词已经保存在doc/web_panel_interface_spec.md里了可以看一下。主要保证大模型的输入输出符合代码处理要求即可"

## Clarifications

### Session 2026-01-22

- Q: `student_scores` 的键如何映射学生标识？ → A: `student_scores` 的键严格复用输入中的学生标识（原样字符串）
- Q: 回退到独立请求评分时是否复用既有评分标准？ → A: 回退时复用已有 `grading_standard` 直接继续评分
- Q: 批量评分输入为空时如何处理？ → A: 返回 `{ "student_scores": {} }` 并视为成功
- Q: 解析失败或字段缺失时如何处理？ → A: 解析失败或字段缺失时重试直到结构完整，否则回退
- Q: `student_scores` 条目允许哪些字段？ → A: 仅允许 `score` 与 `scoring_criteria` 两个字段

## User Scenarios & Testing *(mandatory)*

### User Story 1 - 生成评分标准与初始评分 (Priority: P1)

批改负责人希望系统在一次准备阶段中直接产出评分标准，并同时给出样本学生的评分与依据，以便后续评分一致可追溯。

**Why this priority**: 评分标准是后续所有评分的一致性基础，缺失将导致批改不可用。

**Independent Test**: 仅运行准备阶段即可得到评分标准与样本评分，且输出可被流程解析并保存。

**Acceptance Scenarios**:

1. **Given** 有题目与样本学生作答，**When** 触发准备阶段，**Then** 输出包含 `grading_standard` 与 `student_scores` 且为可解析 JSON
2. **Given** 样本中存在空白作答，**When** 触发准备阶段，**Then** 空白作答学生评分为 0 并包含评分依据

---

### User Story 2 - 批量评分并满足输出约束 (Priority: P2)

批改负责人希望系统能基于既有评分标准对剩余学生进行批量评分，并确保输出字段严格符合后续处理要求。

**Why this priority**: 输出格式不稳定会直接导致评分结果无法入库或展示。

**Independent Test**: 在已有评分标准的前提下，单独运行批量评分即可得到全部学生评分 JSON。

**Acceptance Scenarios**:

1. **Given** 已生成评分标准与待评分学生列表，**When** 执行批量评分，**Then** 每个响应仅包含 `student_scores` 且字段完整
2. **Given** 学生作答包含文本或图片描述，**When** 执行批量评分，**Then** 评分依据简短可解释且不含多余字段

---

### User Story 3 - 模式选择与回退 (Priority: P3)

批改负责人希望系统可在“共享上下文评分”与“独立请求评分”之间选择，并在上下文不足或解析失败时自动回退，以保证任务完成。

**Why this priority**: 模式切换与回退决定可用性与稳定性，影响整体批改成功率。

**Independent Test**: 通过切换模式配置并触发异常条件验证回退逻辑是否生效。

**Acceptance Scenarios**:

1. **Given** 选择共享上下文且并发为 1，**When** 执行评分，**Then** 学生按输入顺序依次完成评分
2. **Given** 共享上下文不足或解析失败，**When** 重试仍失败，**Then** 自动切换为独立请求评分并继续完成

---

### Edge Cases

- 当批量评分输入为空或数量不足时，系统返回 `{ "student_scores": {} }` 并视为成功
- 当模型输出缺少必要字段时，系统如何重试与回退？
- 当评分标准过长导致上下文不足时，系统如何降级处理？

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: 系统必须在准备阶段单次输出评分标准与样本学生评分结果，不允许存在 pass 观察阶段
- **FR-002**: 系统必须在批量评分阶段仅输出 `student_scores`，且每个学生包含分数与评分依据
- **FR-003**: 系统必须支持“共享上下文评分”与“独立请求评分”两种模式，并可按配置切换
- **FR-004**: 当选择共享上下文且并发为 1 时，系统必须按输入顺序依次完成评分
- **FR-005**: 当共享上下文不足或解析失败超出重试上限时，系统必须自动回退到独立请求评分
- **FR-006**: 系统必须支持配置并发数与批量大小，并确保并发执行不会互相污染评分标准
- **FR-007**: 系统必须移除所有 pass 模式提示词与 `{number}` / `{number_}` 占位符
- **FR-008**: 系统必须对模型输出进行结构校验，若解析失败或字段缺失则重试，超出重试上限后回退
- **FR-009**: 系统必须使用输入中的学生标识作为 `student_scores` 的键，不得改写或替换
- **FR-010**: 回退到独立请求评分时，系统必须复用已有 `grading_standard`，不得重新生成
- **FR-011**: 当批量评分输入为空时，系统必须返回 `{ "student_scores": {} }` 并视为成功
- **FR-012**: `student_scores` 条目仅允许 `score` 与 `scoring_criteria` 两个字段，不得扩展或替换

### Key Entities *(include if feature involves data)*

- **GradingStandard**: 评分标准文本，作为后续评分依据
- **StudentScore**: 学生评分条目，包含学生标识（与输入一致）、分数、评分依据
- **GradingJob**: 一次批改任务，包含准备阶段与批量评分阶段的输入与结果
- **LLMConfig**: 模式与并发相关配置，用于控制评分策略与吞吐

### Assumptions

- 批改流程以“题目 + 学生作答列表”为输入，学生标识在输入中唯一且稳定
- 输出 JSON 由系统解析并入库，任何非 JSON 输出视为失败并触发重试或回退
- 依赖：评分模型服务在任务执行期可用，且题目与学生作答已完整准备

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% 的准备阶段响应包含可解析 JSON，且同时包含 `grading_standard` 与 `student_scores`
- **SC-002**: 99% 的批量评分响应包含可解析 JSON，且仅包含 `student_scores` 与必要字段
- **SC-003**: 在并发为 1 且共享上下文模式下，评分结果顺序与输入顺序一致
- **SC-004**: 发生上下文不足或解析失败时，自动回退后仍能完成批改任务，人工介入率低于 5%
