# Tasks: Web Control Panel

**Feature Branch**: `005-web-control-panel`
**Spec**: [specs/005-web-control-panel/spec.md](specs/005-web-control-panel/spec.md)

## Implementation Strategy

-   **MVP Scope**: Phase 1 (Setup) + Phase 2 (Foundational) + Phase 3 (User Story 1 - Configuration Management).
-   **Incremental Delivery**: Build the core web server and DB first, then add auth, then config management, and finally task management.
-   **Testing**: Unit tests for backend logic will be written before or alongside implementation.

## Phase 1: Setup

*Goal: Initialize project structure and dependencies.*

- [X] T001 Create web_panel directory structure with subdirectories (routers, services, templates, static)
- [X] T002 Update requirements.txt with FastAPI, Uvicorn, SQLAlchemy, Pydantic, Passlib, Python-Multipart, Jinja2
- [X] T003 Create web_panel/__init__.py and web_panel/main.py with basic FastAPI app shell

## Phase 2: Foundational

*Goal: Implement core infrastructure (DB, Auth, Models) required for all user stories.*

- [X] T004 Create database.py with SQLAlchemy engine and session factory
- [X] T005 Create models.py with User, Config, and Task SQLAlchemy models
- [X] T006 [P] Create schemas.py with Pydantic models for User, Config, and Task
- [X] T007 [P] Implement crud.py with basic DB operations (get_user, create_user, get_config, update_config)
- [X] T008 Implement dependencies.py for DB session injection
- [X] T009 Implement security utility in dependencies.py (password hashing, JWT token creation)
- [X] T010 Implement auth router in routers/auth.py (login endpoint, token generation)
- [X] T011 Create base.html and login.html templates
- [X] T012 Implement startup event in main.py to create initial admin user from env vars
- [X] T013 Create test_auth.py to verify login and token generation

## Phase 3: User Story 1 - View and Manage Configuration (P1)

*Goal: Allow administrators to view and edit application settings via the web panel.*

- [X] T014 [US1] Implement config migration logic in services/config_loader.py (seed DB from config/args.py)
- [X] T015 [US1] Create CRUD operations for bulk config updates in crud.py
- [X] T016 [US1] Implement GET /configs and PUT /configs endpoints in routers/config.py
- [X] T017 [US1] [P] Create dashboard.html template with configuration tab layout
- [X] T018 [US1] Implement frontend logic in static/main.js to fetch and display configurations
- [X] T019 [US1] Implement frontend logic in static/main.js to handle config form submission
- [X] T020 [US1] Refactor core application to read config from DB (or fall back to defaults) - Create config/db_provider.py
- [X] T021 [US1] Create test_config.py to verify config retrieval and updates

## Phase 4: User Story 2 - Monitor and Trigger Tasks (P2)

*Goal: Allow administrators to control and monitor crawling and grading tasks.*

- [X] T022 [US2] Implement task state management in services/task_manager.py (singleton pattern, lock mechanism)
- [X] T023 [US2] Implement custom logging handler in services/logger.py to capture logs to asyncio queue
- [X] T024 [US2] [P] Implement POST /tasks endpoint to trigger crawl/grade tasks
- [X] T025 [US2] [P] Implement GET /tasks endpoint to list task history
- [X] T026 [US2] Implement GET /tasks/{task_id}/logs endpoint using SSE (StreamingResponse)
- [X] T027 [US2] Update dashboard.html to include Tasks tab
- [X] T028 [US2] Implement frontend logic to poll task status and render log stream
- [X] T029 [US2] Integrate crawler execution logic into services/task_manager.py
- [X] T030 [US2] Integrate grader execution logic into services/task_manager.py
- [X] T031 [US2] Create test_tasks.py to verify task triggering and locking logic

## Phase 5: Polish & Cross-Cutting

*Goal: Finalize UI/UX and ensure robustness.*

- [X] T032 Add error handling and flash messages to frontend
- [X] T033 Polish UI with CSS (Bootstrap or custom styles)
- [X] T034 Verify all hardcoded paths and timeouts are replaced with config lookups
- [X] T035 Create README section explaining how to run the web panel

## Dependencies

1.  Phase 1 (Setup) must be completed first.
2.  Phase 2 (Foundational) blocks Phase 3 and 4.
3.  Phase 3 (Config) and Phase 4 (Tasks) can be partially parallelized, but Task Manager needs Config to run tasks correctly.

## Parallel Execution Examples

-   **US1**: T017 (Frontend Template) and T016 (Backend API) can be developed in parallel.
-   **US2**: T024/T025 (API Endpoints) and T027 (Frontend Template) can be developed in parallel.
