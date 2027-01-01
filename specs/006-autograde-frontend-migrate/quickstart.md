# Quickstart: Autograde Frontend Migration

## Prerequisites

- Python >=3.10
- Dependencies installed via project tooling (see `pyproject.toml`)

## Run the Web Panel

```bash
uvicorn web_panel.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser.

## Login

Set initial admin credentials if needed (defaults to `admin` / `admin`):

```bash
export ADMIN_USER="admin"
export ADMIN_PASSWORD="secure_password"
```

## Verify Autograde UI

1. Log in as admin.
2. Navigate to the autograde section in the dashboard or open `/autograde`.
3. Confirm all controls from specs + doc interface list are visible.
4. Start a task and verify status updates, logs, and per-item results are visible.

## Troubleshooting

- If login fails, delete `web_panel.db` to re-initialize credentials.
- If a task is stuck in `running`, clear or update the task status before retrying.
