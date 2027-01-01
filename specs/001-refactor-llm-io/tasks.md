---

description: "Task list for LLM 批改流程重构（无 pass）"
---

# Tasks: LLM 批改流程重构（无 pass）

**Input**: Design documents from `/Users/jixiaojian/Desktop/code/Chaoxing_Homework/specs/001-refactor-llm-io/`  
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: 未要求测试任务。

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 同步无 pass 提示词与默认配置

- [X] T001 Update no-pass prepare prompt in `config/config.json` (replace `{number}`/`{number_}` and pass wording)
- [X] T002 [P] Update no-pass prepare prompt default in `config/_args.py`
- [X] T003 [P] Update no-pass prepare prompt default in `config/args.py`
- [X] T004 [P] Update no-pass prepare prompt in `web_panel/services/config_loader.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 新配置与基础能力，阻塞全部用户故事

- [X] T005 Add new LLM config fields to CLI config in `config/config_manager.py`
- [X] T006 [P] Add new LLM config defaults in `config/config.json`
- [X] T007 [P] Add new LLM config arguments in `config/_args.py`
- [X] T008 [P] Add new LLM config arguments in `config/args.py`
- [X] T009 [P] Expose new LLM config fields in `web_panel/services/config_loader.py`
- [X] T010 Create JSON output validation helper in `grader/llm_validation.py`
- [X] T011 Update backend interface definitions in `grader/interface.py`

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - 生成评分标准与初始评分 (Priority: P1) 🎯 MVP

**Goal**: 准备阶段单次生成 `grading_standard` 与样本评分，取消 pass 观察

**Independent Test**: 仅运行准备阶段能返回可解析 JSON（包含 `grading_standard` 与 `student_scores`）

### Implementation for User Story 1

- [X] T012 [US1] Remove pass placeholders and assistant prefill in `grader/message_builder.py`
- [X] T013 [US1] Remove pass context injection from `grader/score_processor.py`
- [X] T014 [US1] Implement prepare flow with strict JSON parsing in `grader/score_processor_v2.py`
- [X] T015 [US1] Wire `create_prepare_result` into `grader/homework_grader.py` and persist `grading_standard` + sample scores

**Checkpoint**: User Story 1 should be fully functional and testable independently

---

## Phase 4: User Story 2 - 批量评分并满足输出约束 (Priority: P2)

**Goal**: 批量评分只输出 `student_scores` 且字段严格受限

**Independent Test**: 在已有评分标准下执行批量评分，返回仅含 `student_scores` 的 JSON

### Implementation for User Story 2

- [X] T016 [US2] Enforce `student_scores`-only output and field validation in `grader/score_processor_v2.py`
- [X] T017 [US2] Handle empty input as `{ \"student_scores\": {} }` in `grader/homework_grader.py`
- [X] T018 [US2] Normalize stored scores to `{score, scoring_criteria}` in `grader/file_manager.py`

**Checkpoint**: User Stories 1 AND 2 should both work independently

---

## Phase 5: User Story 3 - 模式选择与回退 (Priority: P3)

**Goal**: 支持 Responses/Completions 双链路与 shared/chain/independent 模式，并实现回退

**Independent Test**: 切换后端与上下文模式可运行；当 Responses 失败时自动回退到 Completions

### Implementation for User Story 3

- [X] T019 [US3] Add Chat Completions backend in `grader/completions_client.py`
- [X] T020 [US3] Refactor Responses backend to support shared/chain in `grader/llm_client.py`
- [X] T021 [US3] Update context handling + concurrency in `grader/score_processor_v2.py`
- [X] T022 [US3] Select backend/mode and implement fallback in `grader/homework_grader.py`

**Checkpoint**: All user stories should now be independently functional

---

## Phase N: Polish & Cross-Cutting Concerns

**Purpose**: 文档与验证补充

- [X] T023 [P] Update quickstart config keys in `specs/001-refactor-llm-io/quickstart.md`
- [X] T024 Run quickstart validation and record results in `specs/001-refactor-llm-io/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup completion - BLOCKS all user stories
- **User Stories (Phase 3+)**: Depend on Foundational completion
- **Polish (Final Phase)**: Depends on targeted stories being complete

### User Story Dependencies

- **User Story 1 (P1)**: Starts after Foundational - no dependency on other stories
- **User Story 2 (P2)**: Starts after Foundational - depends on User Story 1 output format
- **User Story 3 (P3)**: Starts after Foundational - integrates with User Story 1/2 flow

### Parallel Opportunities

- Phase 1 tasks T002-T004 can run in parallel
- Phase 2 tasks T006-T009 can run in parallel
- Within Phase 3, T012 and T013 can run in parallel

---

## Parallel Example: User Story 1

```bash
Task: "Remove pass placeholders and assistant prefill in grader/message_builder.py"
Task: "Remove pass context injection from grader/score_processor.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational
3. Complete Phase 3: User Story 1
4. Validate prepare output JSON and saved grading standard

### Incremental Delivery

1. Add User Story 2 with strict output constraints
2. Add User Story 3 with backend switching + fallback
3. Finish Polish phase for quickstart validation
