# Research Notes: 作业批量模板上传

## Decision 1: 复用 Playwright 页面定位与上传流程

- **Decision**: 在 `crawler/processor.py` 中新增上传逻辑，沿用现有“下载模板”弹窗定位方式（frame + 文本定位）并在同一弹窗内完成文件上传。
- **Rationale**: 现有代码已在同一弹窗内完成模板下载，复用定位策略风险最低，且与当前页面结构最一致。
- **Alternatives considered**:
  - 直接构造 HTTP 请求绕过页面上传（需要逆向接口与鉴权，风险高）。
  - 通过前端上传本地文件（与“自动使用系统生成模板”要求冲突）。

## Decision 2: 复用任务执行模型

- **Decision**: 使用现有任务管理（`web_panel/services/task_manager.py`）新增上传任务类型，统一状态与日志处理。
- **Rationale**: 任务系统已有并发控制与日志流，适合管理上传流程与失败重试。
- **Alternatives considered**:
  - 同步阻塞式上传（影响 UI 体验，失败处理复杂）。
  - 新建独立任务系统（重复建设）。

## Decision 3: 数据持久化与状态展示

- **Decision**: 在 `assignments` 表新增上传状态与最近一次上传时间字段，并增加上传历史记录表。
- **Rationale**: 既满足前端展示，也可追溯历史上传记录与失败原因。
- **Alternatives considered**:
  - 仅在任务表中追踪（不便于从作业视角查询）。
  - 仅保存最新状态不留历史（与需求“保留历史记录”冲突）。

## Decision 4: 失败处理策略

- **Decision**: 失败自动重试 1 次，失败原因仅记录不直接展示原始错误，前端提供一键重试。
- **Rationale**: 外部平台偶发波动需要自动重试；前端展示通用错误避免暴露外部细节。
- **Alternatives considered**:
  - 不自动重试（成功率降低）。
  - 直接展示原始错误（可用性与安全性较差）。
