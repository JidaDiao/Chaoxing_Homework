# cx 外部 Agent 批改指南

用 `cx` 或 `python -m cli` 执行。全局参数 `--db PATH` 只切换 SQLite 文件，默认使用面板的 DATABASE_URL 或当前目录 web_panel.db。新测试库同时隔离 DATA_ROOT_DIR、LOG_DIR、WEB_PANEL_DATA_DIR。已有库沿用面板密钥目录和工作目录。不要向外部发送凭据、二维码、学生答卷或日志。

每次调用加 `--json`，stdout 只有一个 JSON 对象，日志与进度在 stderr。`ok` 是布尔值，`command` 为命令路径，`exit_code` 与进程码相同，`data` 为结果或含 error 的对象，`warnings`、`next_actions` 为字符串数组。先检查退出码再读数据。建议命令仅作提示，不要直接拼接到 shell。

|退出码|处理|
|---|---|
|0|成功，仍需检查 warnings、复核数和 dry-run 的 ready|
|1|运行错误，查看任务日志和结果，避免重复提交|
|2|参数或格式无效，检查子命令 --help|
|3|会话不可用，先登录|
|4|前置条件冲突，刷新作业、标准或任务状态|
|5|需要确认，停止自动推进并交给教师或授权 Agent|

## 操作顺序

1. `cx auth status` 检查本地会话。`cx auth login-password [--username 用户名] [--password-stdin]` 默认使用本地配置。`cx auth login-qr [--save-png 路径] [--wait]` 不等待时仅预览二维码，扫码登录需带 `--wait`，在同一进程内完成确认。首次登录前先初始化面板管理员或提供 ADMIN_PASSWORD。结束时可用 `cx auth logout`。
2. `cx config list`、`cx config get KEY`、`cx config set KEY VAL` 读取或设置配置。字符串原样输入，其他类型使用 JSON。设敏感字段用 `-` 从 stdin 读一行，读取时会脱敏。`cx catalog refresh` 同步目录，`cx catalog courses`、`cx catalog classes COURSE_ID`、`cx catalog assignments CLASS_ID [--only-ungraded]` 读取本地目录和标准状态。
3. `cx crawl run (--assignment ID... | --class ID | --course ID)` 前台等待爬取。`cx crawl inspect ID` 查看题目与名单，`cx crawl student ID 姓名` 检查答卷。ID 为作业 ID，复核和任务命令使用各自返回的 ID。
4. `cx rubric precheck ID` 离线检查空白、截图、参数冲突、重复答案及平行班。`cx rubric prepare ID [--note 补充] [--q-note '题目1=要求'] [--reuse-parallel | --reuse-from RID]` 创建草稿。`cx rubric reuse ID --from RID` 复制同课程同题的锁定标准并保留本班统计。复用后仍需锁定。
5. `cx rubric show ID` 对照 precheck、parallel、common_patterns、rubric.questions 和 anchors。`cx rubric update ID [--note 说明] [--q-note '题目1=说明'] [--accept-pattern PID...] [--reject-pattern PID...] [--from-file 文件 | --regenerate]`。逐题说明可重复，空字符串清除。`cx rubric export ID -o 标准.json` 后编辑其中的 rubric 对象，导入时仅替换该对象。每题 items 是 description 和 points 的数组，合计须与 max_score 相差不超过 0.01。grading_mode 取 standard、skipped_full_credit 或 skipped_redistribute，分别按原题、免做给满分或按其余题满分比例重分配。教师补充优先于题干和参考答案。完成检查后 `cx rubric lock ID`。变更前 `cx rubric unlock ID`。
6. `cx grade run ID... [--auto-approve] [--auto-accept-oral] [--note 说明] [--batch-size N] [--concurrency N] [--rubric-id RID]` 同步等待任务结果，默认每批 1 人，并发 3。未锁定返回 5。仅在明确授权时加 `--auto-approve`，发现异常空白仍按原题打分并提示 oral_rule_alert。仅额外指定 `--auto-accept-oral` 才在自动锁定时按异常空白免做给满分。已锁定标准保持原样。`cx grade status TASK_ID`、`cx grade logs TASK_ID` 查看结果。批改工作目录 `_tasks/TASK_ID` 包含 grading_report.json、原始逐题成绩、归一化成绩和 Excel。
7. `cx scores show ID [--filter all|review|low|high|zero|override]` 过滤学生，summary 仍为全班。低分小于 60，高分不低于 90。`cx scores override ID --student 姓名 --score 分数 [--criteria 评语] [--clear-review]`。`cx scores batch-override ID --from-file 文件` 接受 JSON 数组，如 `[{"name":"张三","score":82,"scoring_criteria":"核验通过","clear_manual_review":true}]`。确认附件后才清除复核。
8. `cx plagiarism check ID... [--image-similarity] [--force-refresh]` 获取复核 ID。`cx plagiarism history`、`cx plagiarism show REVIEW_ID` 查看证据。`cx plagiarism decide REVIEW_ID --groups 组ID... --mode cap|deduct --amount 59` 保存封顶或扣分决策。支持 作业ID:组ID、all 或 none。`cx plagiarism exempt list`、`cx plagiarism exempt add 姓名...`、`cx plagiarism exempt remove 姓名...` 维护豁免。
9. `cx upload run ID... [--review-id REVIEW_ID | --skip-plagiarism] --dry-run` 只检查本地条件，不上传。核对 ready、人工复核人数和处罚。只有明确获得真实上传授权后才可去掉 `--dry-run`，须提供已保存决策的复核 ID 或明确跳过查重。`cx upload history ID` 核实结果，结果不明时禁止盲目重试。
10. `cx tasks list [--limit N]`、`cx tasks show TASK_ID`、`cx tasks cancel TASK_ID`、`cx tasks retry TASK_ID` 管理任务。失败或停止的爬取及批改可重试。`cx storage stats` 查看占用。先 `cx storage cleanup` 预览，获准后才可 `cx storage cleanup --apply` 删除。`cx guide --json` 返回本指南。
