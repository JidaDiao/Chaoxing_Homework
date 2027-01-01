# Quickstart: Web Control Panel Development

## Prerequisites

-   Python 3.11+
-   `pip install -r requirements.txt` (including `fastapi`, `uvicorn`, `sqlalchemy`, `jinja2`)

## Running the Web Panel

1.  **Set Initial Credentials** (First run only):
    ```bash
    export ADMIN_USER="admin"
    export ADMIN_PASSWORD="secure_password"
    ```

2.  **Start the Server**:
    ```bash
    uvicorn web_panel.main:app --reload
    ```

3.  **Access the Dashboard**:
    -   Open `http://127.0.0.1:8000` in your browser.
    -   Login with the credentials set in step 1.

## Development Workflow

### Adding a New Configuration Item
1.  Add the key/value to `config/args.py` (for default).
2.  If running, the app will auto-seed it to SQLite on next restart (or you can manually add it via the UI if you implement an "Add" feature).

### Modifying Task Logic
-   Crawler logic is in `crawler/`.
-   Grader logic is in `grader/`.
-   The web panel invokes these via `web_panel/services/task_manager.py`. Ensure any new dependencies are imported there.

### API Documentation
-   Swagger UI is available at `http://127.0.0.1:8000/docs`.

## Troubleshooting

-   **"Task already running"**: Check the `tasks` table in `web_panel.db`. If the server crashed, you might need to manually update a stuck "running" status to "failed".
-   **Login fails**: Delete `web_panel.db` to trigger a re-initialization with the environment variables.
