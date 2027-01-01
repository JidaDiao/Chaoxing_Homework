# Data Model: 响应式评分接口迁移

## Entities

### GradingSession
- Represents: 作业级评分 session
- Fields:
  - homework_id
  - session_id
  - status (active/closed)

### GradingStandard
- Represents: 评分标准文本
- Fields:
  - session_id
  - standard_text
  - created_at

### ScoreBatch
- Represents: 批量评分请求
- Fields:
  - batch_id
  - session_id
  - student_ids
  - status (pending/succeeded/failed)

### StudentScore
- Represents: 学生评分结果
- Fields:
  - student_id
  - score
  - scoring_criteria
  - success
  - error_message

## Relationships

- GradingSession 1:1 GradingStandard
- GradingSession 1:N ScoreBatch
- ScoreBatch 1:N StudentScore

## Validation Rules

- session_id 必须与 homework_id 绑定，禁止跨作业复用。
- batch size 必须为 3-5 名学生。
- scoring_criteria 必须与 student_id 对应。
