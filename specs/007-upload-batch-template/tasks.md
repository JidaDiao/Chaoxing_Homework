# Tasks: 作业批量模板上传

**Input**: Design documents from `/specs/007-upload-batch-template/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: 未要求 TDD，本任务清单不包含测试任务。

**Organization**: 按用户故事分组，确保每个故事可独立实现与验收。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 可并行（不同文件且无依赖）
- **[Story]**: 对应用户故事（US1/US2/US3）
- 每条任务包含明确文件路径

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 规范化设计产物，确保实现与合约一致

- [x] T001 校验并对齐接口合约文档 `specs/007-upload-batch-template/contracts/web_panel.upload-template.openapi.yaml`
- [x] T002 校验并补充快速上手步骤 `specs/007-upload-batch-template/quickstart.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 数据与基础设施准备（阻塞所有用户故事）

- [x] T003 在作业模型补充上传字段 `web_panel/models.py`
- [x] T004 新增上传历史模型 `web_panel/models.py`
- [x] T005 扩展作业与上传记录的序列化模型 `web_panel/schemas.py`
- [x] T006 增加上传状态/记录的 CRUD 方法 `web_panel/crud.py`
- [x] T007 在启动迁移中补充新字段检查与补丁 `web_panel/main.py`

**Checkpoint**: 基础数据结构可用

---

## Phase 3: User Story 1 - 上传已批改作业的批量模板 (Priority: P1) 🎯 MVP

**Goal**: 管理员可触发上传，系统自动使用模板并完成上传任务

**Independent Test**: 选择已批改作业点击上传，任务创建成功且状态更新为“已上传”

### Implementation for User Story 1

- [x] T008 [US1] 增加上传任务类型与任务状态写入 `web_panel/services/task_manager.py`
- [x] T009 [US1] 新增上传触发接口与请求/响应结构 `web_panel/routers/course_crawl.py`, `web_panel/schemas.py`
- [x] T010 [P] [US1] 在爬虫中实现模板上传流程（复用弹窗定位）`crawler/processor.py`
- [x] T011 [US1] 任务执行时读取模板并写入上传记录 `web_panel/services/task_manager.py`, `web_panel/crud.py`
- [x] T012 [US1] 前端调用上传接口与按钮交互 `src/autograde-pro/components/GradeHomeworkView.tsx`, `src/autograde-pro/services/mockApi.ts`

**Checkpoint**: 通过前端触发完成一次上传并记录历史

---

## Phase 4: User Story 2 - 识别与展示上传状态 (Priority: P2)

**Goal**: 作业列表/详情清晰展示上传状态与最近一次上传时间

**Independent Test**: 打开作业列表与详情，状态与时间显示正确

### Implementation for User Story 2

- [x] T013 [US2] 扩展作业类型定义与字段映射 `src/autograde-pro/types.ts`
- [x] T014 [US2] 增加上传状态展示组件 `src/autograde-pro/components/UploadStatusBadge.tsx`
- [x] T015 [US2] 在列表与详情渲染状态与时间 `src/autograde-pro/components/GradeHomeworkView.tsx`

**Checkpoint**: 状态展示与后端数据一致

---

## Phase 5: User Story 3 - 限制未批改作业上传 (Priority: P3)

**Goal**: 未批改作业无法上传且提示明确

**Independent Test**: 未批改作业点击上传被阻止并提示原因

### Implementation for User Story 3

- [x] T016 [US3] 上传接口校验作业是否已批改并返回明确错误 `web_panel/routers/course_crawl.py`
- [x] T017 [US3] 前端禁用/隐藏未批改作业上传入口并提示 `src/autograde-pro/components/GradeHomeworkView.tsx`

**Checkpoint**: 未批改作业无法触发上传

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: 失败处理与体验细节

- [x] T018 [P] 统一失败提示文案与重试入口文案 `src/autograde-pro/components/GradeHomeworkView.tsx`
- [x] T019 记录失败原因与自动重试次数 `web_panel/services/task_manager.py`
- [x] T020 [P] 增加上传失败后的前端提示逻辑 `src/autograde-pro/components/UploadStatusBadge.tsx`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: 无依赖，可立即开始
- **Foundational (Phase 2)**: 依赖 Phase 1，阻塞所有用户故事
- **User Stories (Phase 3-5)**: 依赖 Phase 2 完成
- **Polish (Phase 6)**: 依赖所选用户故事完成

### User Story Dependencies

- **US1 (P1)**: 依赖 Phase 2
- **US2 (P2)**: 依赖 Phase 2，可与 US1 并行但需后端字段已就绪
- **US3 (P3)**: 依赖 Phase 2，通常在 US1 完成后收尾

### Parallel Opportunities

- Phase 2 中不同文件任务可并行（T003-T007 除同文件任务）
- US1 中爬虫上传逻辑可与后端任务并行（T010）
- US2 中组件与渲染可并行（T013-T015 需顺序调整）

---

## Parallel Example: User Story 1

```bash
Task: "增加上传任务类型与任务状态写入 web_panel/services/task_manager.py"
Task: "在爬虫中实现模板上传流程 crawler/processor.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. 完成 Phase 1 + Phase 2
2. 实现 US1（Phase 3）并验证上传链路
3. **停止并验收**：已批改作业可上传并记录历史

### Incremental Delivery

1. 完成 US1 → 验收上传
2. 完成 US2 → 验收状态展示
3. 完成 US3 → 验收限制逻辑
4. 完成 Phase 6 体验优化
