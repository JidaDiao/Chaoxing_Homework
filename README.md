# Chaoxing_Homework 自动化作业爬取与批改系统

Playwright 爬取学习通作业，批改器使用大模型或平台客观题得分生成成绩。FastAPI 控制面板提供 React 单页应用，可查看真实任务趋势、核验附件、调整成绩、查重复核、上传模板及预览存储清理。

## 快速开始

需要 Python 3.10+、uv 和 make。使用仓库内置的静态页面无需 Node.js，重新构建前端需要 Node.js 和 npm。

```bash
make install             # uv sync --frozen
make playwright-install  # 安装 Chromium，实际爬取时需要
make web                 # 默认 http://127.0.0.1:8000/，可用 PORT=8001 覆盖
```

首次启动前请设置强密码。通过环境变量或项目根目录的本地 `.env` 配置，已设置的环境变量优先。不要将账号、密钥或学生数据提交到仓库。

- `ADMIN_USER` / `ADMIN_PASSWORD` 用于首次创建管理员。默认均为 `admin`，已有用户的密码不会随变量变化重置。登录使用 Bearer 令牌或 HttpOnly Cookie。
- `DISABLE_AUTH` 默认关闭。仅在可信本机直连调试时设置为 `true`，此时无代理头的回环请求以管理员身份执行。使用代理或共享设备时请保持关闭。
- `DATABASE_URL` 默认 `sqlite:///./web_panel.db`。`DATA_ROOT_DIR` 用于初始化面板数据根目录，之后可在面板配置中调整 `data_root_dir`。`LOG_DIR` 指定任务日志目录。一个数据库只运行一个面板进程。
- `API_KEY` / `BASE_URL` 选择模型服务。`COURSE_URLS` 是逗号分隔的课程地址。`PHONENUMBER` / `PASSWORD` 用于密码登录。面板首次初始化可用 `USE_QR_CODE` 选择二维码登录。面板的配置保存到数据库，未编辑的密钥回传掩码，显式清空使用空字符串。
- 详见 [面板运行说明](web_panel/README.md)，包括签名和加密密钥的备份、成绩优先级和清理范围。

## CLI 与开发

```bash
.venv/bin/python main.py --help
make run                 # 实际执行爬取和批改
make run MODE=grade      # 仅批改，MODE=crawl 仅爬取
make test                # .venv/bin/pytest
make lint                # .venv/bin/ruff check .
make frontend-build      # npm ci、TypeScript 检查和 Vite 构建
```

CLI 使用 `config/args.py` 解析参数，关闭二维码登录可传 `--use_qr_code false`。Web 与 CLI 分别读取自己的配置。前端源码在 `src/autograde-pro/`，静态产物在 `src/static/autograde-pro/`，修改前端后需同步构建。

测试在导入应用前启用 `FASTAPI_TESTING=1`，跳过面板的 dotenv 加载，切换至临时数据库、数据、密钥及日志目录。默认使用本地样本与模拟外部服务。可用 `RUN_PANEL_BROWSER=1 make test` 增加本机浏览器冒烟验证。
