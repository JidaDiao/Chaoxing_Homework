# Quickstart: Panel Course Crawl Flow

## Prerequisites

- Python 3.10+
- 已安装项目依赖（见 `pyproject.toml`）

## Run Web Panel

```bash
export ADMIN_USER="admin"
export ADMIN_PASSWORD="admin"
uvicorn web_panel.main:app --reload --port 8000
```

## Basic Flow (API)

1) 获取学习通二维码  
`GET /chaoxing/session/qr`

2) 轮询确认扫码  
`POST /chaoxing/session/qr/confirm`

3) 或使用账号密码登录  
`POST /chaoxing/session/password`

4) 获取课程/班级/作业  
`GET /courses`  
`GET /courses/{course_id}/classes`  
`GET /classes/{class_id}/assignments`

5) 创建爬取任务  
`POST /crawl/jobs` with selection

## Notes

- 数据默认存储在 `web_panel.db`（SQLite）。
- 同一时间只允许一个爬取任务运行。
- 爬取失败自动重试最多 3 次，可从已完成项继续。
