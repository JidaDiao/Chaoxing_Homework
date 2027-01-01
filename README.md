# Chaoxing_Homework 自动化作业爬取与批改系统

超星作业自动化解决方案，包含 Playwright 异步爬虫、LLM 批改器，以及 FastAPI 驱动的 Web 控制面板。

## 环境要求

- Python 3.10+
- [uv](https://github.com/astral-sh/uv)（依赖与虚拟环境管理）
- Playwright 运行需安装浏览器内核：`make playwright-install`

## 快速开始

```bash
make install          # 安装依赖（uv sync）
make run              # 运行 CLI：爬取 & 批改
make web              # 启动 Web 控制面板（默认 8000）
make test             # 运行 pytest
make lint             # 运行 ruff 检查
```

## 配置 (.env)

复制 `.env.example`，填入实际值：

- `API_KEY` / `BASE_URL`：LLM 调用凭据与地址
- `PHONENUMBER` / `PASSWORD`：超星登录账号（未使用二维码时必填）
- `USE_QR_CODE`：是否使用二维码登录（默认 `true`）
- `COURSE_URLS`：逗号分隔的课程 URL 列表
- `ADMIN_USER` / `ADMIN_PASSWORD`：Web 控制面板初始管理员

## 目录结构

```
Chaoxing_Homework/
├── Makefile                 # 常用命令
├── main.py                  # CLI 入口（crawl/grade/all）
├── core/                    # Playwright 浏览器管理
├── crawler/                 # 爬虫客户端、认证与处理逻辑
├── grader/                  # 批改器、文件与消息构建
├── web_panel/               # FastAPI Web 控制面板
├── scripts/                 # 手动验证/一次性工具脚本
├── tests/                   # Pytest 用例（Web 控制面板）
├── utils/                   # 辅助工具（如下载、图像处理）
├── config/                  # 参数解析（受保护的 _args.py 请通过 .env 覆盖）
├── specs/                   # 功能规格与计划文档
├── _archive/                # 归档的历史/实验脚本（已忽略）
└── uv.lock / pyproject.toml # uv 依赖定义
```

## 运行方式

- **CLI 模式**：`make run` 或 `uv run python main.py --mode all|crawl|grade`
- **Web 控制面板**：`make web`（端口可用 `PORT=8001 make web` 覆盖）
- **端到端验证**：`uv run python scripts/verify_web_panel.py`（可通过 `WEB_PANEL_PORT`、`HEADLESS` 调整）

## 常见问题

- **Playwright 缺浏览器**：执行 `make playwright-install`
- **缺少密钥**：确认 `.env` 中的 `API_KEY`/`ADMIN_*` 已填写
- **登录方式**：二维码登录启用时可不填手机号/密码；关闭时必须提供 `PHONENUMBER`、`PASSWORD`
