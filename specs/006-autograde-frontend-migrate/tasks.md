---

description: "Task list for Autograde Frontend Migration"
---

# Tasks: Autograde Frontend Migration

**Input**: Design documents from `/specs/006-autograde-frontend-migrate/`
**Prerequisites**: plan.md (required), spec.md (required), research.md, data-model.md, contracts/

**Tests**: Not requested in spec; no test tasks included.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Prepare target locations and migration checklist

- [x] T001 Create autograde directories in `web_panel/templates/autograde/` and `web_panel/static/autograde/`
- [x] T002 Create UI coverage checklist in `specs/006-autograde-frontend-migrate/coverage.md` (map specs + doc interfaces to UI controls)
- [x] T003 [P] Create base autograde page shell in `web_panel/templates/autograde/index.html`
- [x] T004 [P] Create base assets `web_panel/static/autograde/autograde.js` and `web_panel/static/autograde/autograde.css`
- [x] T005 [P] Migrate shared UI assets from `autograde-pro/components/ui/*.tsx` to `web_panel/static/autograde/ui/`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core wiring required before any user story

- [x] T006 Create autograde page router in `web_panel/routers/autograde.py` (admin-protected HTML routes)
- [x] T007 Register autograde router in `web_panel/main.py`
- [x] T008 Add autograde navigation entry in `web_panel/templates/dashboard.html`
- [x] T009 Implement API client helper in `web_panel/static/autograde/api.js` (token handling + error normalization)
- [x] T010 [P] Implement shared UI helpers in `web_panel/static/autograde/ui.js` (loading states/toasts)

**Checkpoint**: Foundation ready - user story implementation can now begin

---

## Phase 3: User Story 1 - Run a Complete Autograde Flow (Priority: P1) 🎯 MVP

**Goal**: Configure and start an autograde run from a single UI

**Independent Test**: Log in, open autograde page, fill required inputs, start a run, and see running status

### Implementation for User Story 1

- [x] T011 [P] [US1] Convert `autograde-pro/components/ConfigPanel.tsx` into `web_panel/templates/autograde/partials/config_panel.html`
- [x] T012 [P] [US1] Implement config load/save in `web_panel/static/autograde/config.js` using `/configs`
- [x] T013 [P] [US1] Convert `autograde-pro/components/CourseCrawlView.tsx` into `web_panel/templates/autograde/partials/course_crawl.html`
- [x] T014 [P] [US1] Implement session + course selection in `web_panel/static/autograde/course_crawl.js` using `/chaoxing/session/*`, `/courses`, `/courses/{course_id}/classes`, `/classes/{class_id}/assignments`
- [x] T015 [P] [US1] Convert `autograde-pro/components/TaskManagementView.tsx` into `web_panel/templates/autograde/partials/task_start.html`
- [x] T016 [US1] Implement task creation in `web_panel/static/autograde/task_start.js` using `/tasks` with single-task guard messaging
- [x] T017 [US1] Wire autograde page composition in `web_panel/templates/autograde/index.html` (include partials + assets)

**Checkpoint**: User Story 1 fully functional and testable independently

---

## Phase 4: User Story 2 - Monitor Status and Results (Priority: P2)

**Goal**: Monitor progress, errors, and results in the UI

**Independent Test**: Start a run, observe status updates, open error details on failure, view per-item results on success

### Implementation for User Story 2

- [x] T018 [P] [US2] Convert `autograde-pro/components/TaskList.tsx` into `web_panel/templates/autograde/partials/task_list.html`
- [x] T019 [P] [US2] Implement task list polling in `web_panel/static/autograde/task_list.js` using `/tasks`
- [x] T020 [P] [US2] Convert `autograde-pro/components/LogViewer.tsx` and `autograde-pro/components/FullLogView.tsx` into `web_panel/templates/autograde/partials/logs.html`
- [x] T021 [US2] Implement log streaming in `web_panel/static/autograde/logs.js` using `/tasks/{task_id}/logs` (user-friendly errors)
- [x] T022 [P] [US2] Create task detail page in `web_panel/templates/autograde/task_detail.html`
- [x] T023 [US2] Implement result summary + per-item view in `web_panel/static/autograde/results.js` using `/tasks/{task_id}/results`

**Checkpoint**: User Stories 1 and 2 both work independently

---

## Phase 5: User Story 3 - Access All Specified Controls (Priority: P3)

**Goal**: Ensure all spec + doc interface controls are accessible in UI

**Independent Test**: Verify each documented control has a UI entry point and executes successfully

### Implementation for User Story 3

- [x] T024 [P] [US3] Add task action buttons in `web_panel/templates/autograde/partials/task_actions.html` (cancel/retry/resume)
- [x] T025 [US3] Implement task action handlers in `web_panel/static/autograde/task_actions.js` using `/tasks/{task_id}/cancel`, `/tasks/{task_id}/retry`, `/tasks/{task_id}/resume`
- [x] T026 [P] [US3] Add log management controls in `web_panel/templates/autograde/partials/log_controls.html` (download/clear)
- [x] T027 [US3] Implement log management handlers in `web_panel/static/autograde/log_controls.js` using `/tasks/{task_id}/logs` and `/tasks/{task_id}/logs/download`
- [x] T028 [P] [US3] Add results download control in `web_panel/templates/autograde/partials/results_controls.html`
- [x] T029 [US3] Implement results download in `web_panel/static/autograde/results_controls.js` using `/tasks/{task_id}/results/download`
- [x] T030 [US3] Update `specs/006-autograde-frontend-migrate/coverage.md` to confirm all spec + doc controls are mapped
- [x] T034 [US3] Add crawl job progress UI in `web_panel/templates/autograde/partials/course_crawl.html` using `/crawl/jobs/{job_id}/progress`
- [x] T035 [US3] Render course/class/assignment metadata in `web_panel/static/autograde/course_crawl.js` (course_url, status, due_at, review_url)
- [x] T036 [US3] Handle QR data URLs in `web_panel/static/autograde/course_crawl.js`
- [x] T037 [US3] Extend OpenAPI contract in `specs/006-autograde-frontend-migrate/contracts/web_panel.openapi.yaml` for `/crawl/jobs/{job_id}/progress`

**Checkpoint**: All user stories functional; coverage checklist complete

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Cross-story finishing tasks

- [x] T031 [P] Update `web_panel/README.md` with autograde UI routes and usage
- [x] T032 [P] Update `specs/006-autograde-frontend-migrate/quickstart.md` with autograde page verification steps
- [x] T033 [P] Refine layout and visual consistency in `web_panel/static/autograde/autograde.css`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on Setup completion - BLOCKS all user stories
- **User Stories (Phase 3+)**: Depend on Foundational phase completion
- **Polish (Phase 6)**: Depends on all desired user stories being complete

### User Story Dependencies

- **US1 (P1)**: Can start after Foundational phase; no dependencies on other stories
- **US2 (P2)**: Can start after Foundational phase; uses task list/logs endpoints
- **US3 (P3)**: Can start after Foundational phase; fills remaining controls

### Parallel Opportunities

- Setup: T003, T004, T005 can run in parallel
- Foundational: T009 and T010 can run in parallel
- US1: T011, T012, T013, T014, T015 can run in parallel
- US2: T018, T019, T020, T022 can run in parallel
- US3: T024, T026, T028 can run in parallel

---

## Parallel Example: User Story 1

```bash
# Terminal 1: templates
# T011, T013, T015

# Terminal 2: JS handlers
# T012, T014, T016

# Terminal 3: page wiring
# T017
```

---

## Parallel Example: User Story 2

```bash
# Terminal 1: templates
# T018, T020, T022

# Terminal 2: JS handlers
# T019, T021, T023
```

---

## Parallel Example: User Story 3

```bash
# Terminal 1: templates
# T024, T026, T028

# Terminal 2: JS handlers
# T025, T027, T029
```

---

## Implementation Strategy

- MVP scope: US1 only (autograde run start flow with config + selection)
- Expand to US2 for monitoring and result visibility
- Finish US3 to ensure full coverage of spec + doc interface controls
