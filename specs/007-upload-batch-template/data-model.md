# Data Model: 作业批量模板上传

## Entity: Assignment（作业）

新增字段：
- `upload_status`（string，枚举：未上传 / 已上传 / 上传失败）
- `uploaded_at`（datetime，最近一次上传时间，可为空）
- `upload_error`（text，最近一次失败原因，可为空）

关系：
- 1:N → `UploadRecord`（作业上传历史）
- 1:1 → `ImportTemplate`（系统生成的模板文件）

## Entity: UploadRecord（上传记录）

字段：
- `id`（string/uuid）
- `assignment_id`（string，外键 → Assignment.id）
- `status`（string，枚举：成功 / 失败）
- `started_at`（datetime）
- `finished_at`（datetime，可为空）
- `error_message`（text，可为空）
- `attempt_no`（int，记录同一次上传内的重试次数）

关系：
- N:1 → `Assignment`

## Entity: ImportTemplate（已存在）

说明：系统生成的批量模板文件（xls），上传时直接复用，不允许用户手选。

## State Transitions

- `未上传` → `已上传`（上传成功）
- `未上传` → `上传失败`（上传失败）
- `上传失败` → `已上传`（手动一键重试或自动重试成功）
- `已上传` → `已上传`（允许重复上传，保留历史记录）
