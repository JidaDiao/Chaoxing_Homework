# Quickstart: LLM 批改流程重构（无 pass）

## Prerequisites

- Python 3.10+（项目实际使用 3.12）
- 依赖安装：`make install`
- 配置 `.env`（至少包含 `API_KEY` / `BASE_URL`）

## Configure

在 `.env` 或 Web 控制面板配置中设置与批改相关的参数：

- `llm_backend`: `responses` 或 `completions`
- `llm_context_mode`: `shared` | `chain` | `independent`
- `llm_concurrency`, `llm_batch_size`
- `llm_prepare_sample_count`, `llm_fewshot_count`
- `prepare_system_prompt`, `few_shot_learning_system_prompt`
- `temperature_prepare`, `temperature_gen`
- `max_tokens_prepare`, `max_tokens_gen`
- `top_p_prepare`, `top_p_gen`
- `presence_penalty_prepare`, `presence_penalty_gen`
- `frequency_penalty_prepare`, `frequency_penalty_gen`
- `retry_max`, `retry_backoff_sec`

## Run (CLI)

```bash
make run
```

期望结果：
- 准备阶段输出包含 `grading_standard` 与 `student_scores`
- 评分阶段输出仅包含 `student_scores`

## Run (Web Panel)

```bash
make web
```

期望结果：
- 配置生效后可触发批改任务
- 输出 JSON 字段严格遵循 `student_scores` → `{ score, scoring_criteria }`

## Validation

- 结果：执行失败（二维码登录成功；Responses 调用报 401 无效令牌，批改流程中断）
