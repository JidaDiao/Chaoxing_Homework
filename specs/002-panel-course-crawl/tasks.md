# Tasks: Panel Course Crawl Flow

**Input**: Design documents from `/specs/002-panel-course-crawl/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/, quickstart.md

**Tests**: Not requested in spec; no test tasks included.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Establish minimal scaffolding for new route/service modules.

- [x] T001 Create course crawl router skeleton in `web_panel/routers/course_crawl.py`
- [x] T002 [P] Create Chaoxing client service skeleton in `web_panel/services/chaoxing_client.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Data models and persistence helpers required by all user stories.

- [x] T003 Extend SQLAlchemy models in `web_panel/models.py` for sessions, courses, classes, assignments, crawl_jobs, crawl_job_items, crawl_results
- [x] T004 Add Pydantic schemas in `web_panel/schemas.py` for session status, course/class/assignment, selection, crawl jobs and items
- [x] T005 Add CRUD helpers in `web_panel/crud.py` for session storage, course/class/assignment upsert, crawl job/item/result persistence

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel.

---

## Phase 3: User Story 1 - Login and Course Discovery (Priority: P1) 🎯 MVP

**Goal**: 管理员登录控制面板后，通过学习通账号密码或二维码登录并获取课程列表。

**Independent Test**: 使用管理员凭证登录后，可通过学习通账号密码或二维码登录并返回课程列表。

### Implementation for User Story 1

- [x] T006 [US1] Implement Chaoxing password login flow and cookie persistence in `web_panel/services/chaoxing_client.py` (uses `crawler/auth/password.py`)
- [x] T007 [US1] Implement QR code retrieval + base64 encoding in `crawler/auth/qrcode.py` and expose via `web_panel/services/chaoxing_client.py`
- [x] T008 [US1] Implement QR confirm + session status handling in `web_panel/services/chaoxing_client.py`
- [x] T009 [US1] Add session endpoints in `web_panel/routers/course_crawl.py` for `/chaoxing/session/password`, `/chaoxing/session/qr`, `/chaoxing/session/qr/confirm`, `/chaoxing/session`
- [x] T010 [US1] Implement course list fetch + cache in `web_panel/services/chaoxing_client.py` and expose `GET /courses` in `web_panel/routers/course_crawl.py`
- [x] T011 [US1] Register router and admin auth dependency in `web_panel/main.py`

**Checkpoint**: User Story 1 is fully functional and independently testable.

---

## Phase 4: User Story 2 - Multi-level Selection (Priority: P1)

**Goal**: 按课程→班级→作业层级获取并选择范围。

**Independent Test**: 课程列表可展开到班级与作业列表并返回空状态。

### Implementation for User Story 2

- [x] T012 [US2] Implement class list fetch + cache in `web_panel/services/chaoxing_client.py`
- [x] T013 [US2] Implement assignment list fetch + cache in `web_panel/services/chaoxing_client.py`
- [x] T014 [US2] Add class/assignment endpoints in `web_panel/routers/course_crawl.py` for `/courses/{course_id}/classes` and `/classes/{class_id}/assignments`

**Checkpoint**: User Story 2 is fully functional and independently testable.

---

## Phase 5: User Story 3 - Crawl and Persist Results (Priority: P2)

**Goal**: 选择作业后触发爬取，展示进度并落库结果。

**Independent Test**: 提交选择后创建爬取任务，可查询任务状态与条目结果。

### Implementation for User Story 3

- [x] T015 [US3] Implement crawl job creation + single-job guard in `web_panel/services/task_manager.py`
- [x] T016 [US3] Implement crawl execution with retry + resume behavior in `web_panel/services/task_manager.py`
- [x] T017 [US3] Persist crawl results and item status updates in `web_panel/services/task_manager.py`
- [x] T018 [US3] Add crawl job endpoints in `web_panel/routers/course_crawl.py` for `/crawl/jobs`, `/crawl/jobs/{job_id}`, `/crawl/jobs/{job_id}/items`

**Checkpoint**: User Story 3 is fully functional and independently testable.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Documentation and cross-story alignment.

- [x] T019 [P] Create front-end interface spec in `doc/panel_course_crawl_interface_spec.md`
- [x] T020 [P] Update usage docs in `web_panel/README.md` for new course-crawl flow
- [x] T021 [P] Add course crawl panel UI in `web_panel/templates/dashboard.html`
- [x] T022 [P] Implement course crawl front-end actions in `web_panel/static/main.js`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies.
- **Foundational (Phase 2)**: Depends on Setup completion.
- **User Stories (Phase 3+)**: Depend on Foundational completion; P1 stories first.
- **Polish (Final Phase)**: After required user stories complete.

### User Story Dependencies

- **User Story 1 (P1)**: Starts after Foundational; no dependencies on other stories.
- **User Story 2 (P1)**: Starts after Foundational; relies on Chaoxing client primitives from US1.
- **User Story 3 (P2)**: Starts after Foundational; relies on selection outputs from US2.

---

## Parallel Execution Examples

### User Story 1

If staffed, T007 (QR code retrieval in `crawler/auth/qrcode.py`) can be drafted while T006 (password login in `web_panel/services/chaoxing_client.py`) is implemented, then integrated in T009/T010.

### User Story 2

T012 and T013 can be split between developers if `web_panel/services/chaoxing_client.py` is partitioned into separate helper functions before integration.

### User Story 3

T015/T016 can proceed while T018 prepares route handlers; integration completes after service APIs stabilize.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational
3. Complete Phase 3: User Story 1
4. Validate independent test for US1

### Incremental Delivery

1. Add User Story 2 → Validate independently
2. Add User Story 3 → Validate independently
3. Finalize documentation updates
