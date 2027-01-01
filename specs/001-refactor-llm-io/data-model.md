# Data Model: LLM 批改流程重构（无 pass）

## Entities

### GradingJob

- **id**: 作业批改任务唯一标识
- **status**: `pending` | `preparing` | `prepared` | `grading` | `completed` | `failed`
- **backend**: `responses` | `completions`
- **context_mode**: `shared` | `chain` | `independent`
- **created_at** / **updated_at**
- **question_stem**: 题目与参考答案文本
- **grading_standard**: 评分标准文本
- **student_scores**: `StudentScore` 映射
- **error_message**: 失败原因（若失败）
- **retry_count**: 重试次数
- **config_snapshot**: `LLMConfig`

**State Transitions**:
- `pending` → `preparing` → `prepared` → `grading` → `completed`
- `preparing`/`grading` → `failed`（可触发回退再进入 `grading`）

### StudentAnswer

- **student_id**: 学生标识（输入唯一）
- **content_type**: `text` | `image` | `mixed`
- **content**: 作答内容（文本或图像描述）

### StudentScore

- **student_id**: 学生标识（与输入一致）
- **score**: 0-100 整数
- **scoring_criteria**: 简短评分依据

### GradingStandard

- **content**: 评分标准文本
- **generated_from_sample_count**: 生成评分标准所用样本数

### LLMConfig

- **llm_backend**: `responses` | `completions`
- **llm_context_mode**: `shared` | `chain` | `independent`
- **llm_concurrency**: 并发数
- **llm_batch_size**: 单次请求学生数量
- **llm_prepare_sample_count**: 准备阶段样本数
- **llm_fewshot_count**: few-shot 样本数（仅 completions）
- **prepare_system_prompt** / **few_shot_learning_system_prompt**
- **temperature_prepare** / **temperature_gen**
- **max_tokens_prepare** / **max_tokens_gen**
- **top_p_prepare** / **top_p_gen**
- **presence_penalty_prepare** / **presence_penalty_gen**
- **frequency_penalty_prepare** / **frequency_penalty_gen**
- **retry_max** / **retry_backoff_sec**

## Validation Rules

- `student_scores` 的键必须严格复用输入学生标识
- `student_scores` 条目仅允许 `score` 与 `scoring_criteria` 两个字段
- `score` 必须为 0-100 的整数
- 批量评分空输入必须返回 `{ "student_scores": {} }`
