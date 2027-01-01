# Feature Specification: Web Control Panel

**Feature Branch**: `005-web-control-panel`
**Created**: 2026-01-21
**Status**: Draft
**Input**: User description: "我现在想要给这个项目加一个web控制面板，你帮我看看除了config文件夹里列出来的配置项（有重复的，帮我删除没用的那些）之外还有哪些配置项需要由web控制面板控制"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - View and Manage Configuration (Priority: P1)

As an administrator, I want to log into a secure web panel to view and update all application settings in one place, so that I can quickly configure the system without editing files manually.

**Why this priority**: This is the core functionality of the web control panel and provides the primary user value by simplifying configuration management.

**Independent Test**: Can be tested by logging in, viewing the configuration page, changing a value (e.g., `max_workers`), saving it, and verifying the application uses the new value.

**Acceptance Scenarios**:

1.  **Given** I am on the login page, **When** I enter valid administrator credentials, **Then** I am redirected to the main dashboard.
2.  **Given** I am logged in, **When** I navigate to the "Configuration" page, **Then** I see all settings grouped into logical sections (e.g., LLM, Grading, Crawler).
3.  **Given** I am on the "Configuration" page, **When** I change a value and click "Save", **Then** I receive a confirmation message and the application uses the updated configuration.

---

### User Story 2 - Monitor and Trigger Tasks (Priority: P2)

As an administrator, I want to see the status of background tasks (crawling and grading) and be able to trigger them manually, so I have control over the application's core processes.

**Why this priority**: This provides visibility and control over the application's main functions, which is essential for management and troubleshooting.

**Independent Test**: Can be tested by navigating to the "Tasks" page, viewing the task list, clicking a "Start Grading" button, and seeing a new grading task appear in the list with a "Running" status.

**Acceptance Scenarios**:

1.  **Given** I am logged in, **When** I navigate to the "Tasks" page, **Then** I see a list of past and current tasks with their status (e.g., Pending, Running, Success, Failed) and timestamps.
2.  **Given** I am on the "Tasks" page, **When** I click the "Start New Crawl" button, **Then** a new crawling task is initiated and appears in the task list.

---

### Edge Cases

-   How does the system handle invalid configuration values (e.g., a non-integer for `max_workers`)?
-   What happens if a task (crawling/grading) fails? How is the error presented to the administrator?
-   How does the system prevent multiple administrators from overwriting each other's configuration changes simultaneously?

## Requirements *(mandatory)*

### Functional Requirements

-   **FR-001**: The system MUST provide a secure, password-protected web interface for administrators.
-   **FR-002**: The web interface MUST allow administrators to view, edit, and save all application configurations.
-   **FR-003**: Configurations MUST be grouped into logical categories (e.g., "LLM Settings", "Grading Logic", "Crawler Settings") for clarity.
-   **FR-004**: The system MUST validate configuration inputs to prevent invalid data from being saved.
-   **FR-005**: The core application MUST dynamically use the configuration values managed by the web panel.
-   **FR-006**: The web interface MUST display the status of long-running tasks (crawling, grading), including pending, running, completed, and failed states.
-   **FR-007**: Administrators MUST be able to manually trigger the crawling and grading processes from the web interface.
-   **FR-008**: The system's existing configuration files (`config/*.py`) MUST be refactored to source their values from a single, unified configuration provider that the web panel controls.
-   **FR-009**: The system MUST provide a secure authentication mechanism for the web panel using simple username/password authentication. Passwords MUST be stored using a secure hashing algorithm (e.g., bcrypt).
-   **FR-010**: The web panel MUST allow setting the initial administrator credentials via environment variables (e.g., `ADMIN_USER`, `ADMIN_PASSWORD`).
-   **FR-011**: The system MUST allow configuration of advanced LLM parameters (e.g., temperature) for different grading stages via the web panel.
-   **FR-012**: The system MUST allow configuration of network settings, including request timeouts and wait times for UI interactions.
-   **FR-013**: The system MUST allow configuration of the root directory for storing homework data and results, replacing hardcoded paths.
-   **FR-014**: The system MUST allow configuration of crawler-specific URLs (e.g., login URL) to adapt to potential changes in the target platform.
-   **FR-015**: The system MUST prevent the execution of concurrent background tasks of the same type (e.g., blocking a new crawl if one is already running) to prevent resource conflicts.
-   **FR-016**: The system MUST provide real-time log streaming for active tasks in the web interface to allow administrators to monitor progress and identify issues immediately.
-   **FR-017**: The system MUST use SQLite for storing configurations, users, and task history to minimize deployment dependencies.

## Clarifications

### Session 2026-01-21
- Q: How should the system handle concurrent task execution? → A: **Single Active Task** (Disable start buttons if a task of that type is already running).
- Q: How should task progress be communicated to the user? → A: **Real-time Streaming** (Show a console-like log window that updates as the task progresses).
- Q: What database engine should be used? → A: **SQLite** (Lightweight, file-based, no setup required).

### Key Entities *(include if feature involves data)*

-   **Configuration Item**: Represents a single application setting.
    -   Attributes: Key (string), Value (string/number/boolean), Description (string), Group (string).
-   **Background Task**: Represents a long-running job initiated by the system or an administrator.
    -   Attributes: Task ID, Type (Crawl/Grade), Status (Pending/Running/Success/Failed), Start Time, End Time, Log Output.

## Success Criteria *(mandatory)*

### Measurable Outcomes

-   **SC-001**: Time to modify a configuration setting is reduced from minutes (finding and editing a file, restarting) to seconds (login, change value, save).
-   **SC-002**: An administrator can view the status of any background task within 10 seconds of logging into the panel.
-   **SC-003**: 100% of the application's configurable parameters (as identified in the initial analysis) are manageable via the web UI.
-   **SC-004**: The system prevents invalid configuration values from being saved, with a 100% success rate.