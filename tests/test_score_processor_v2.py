from types import SimpleNamespace

from grader.score_processor_v2 import ScoreProcessorV2


class FakeLLMClient:
    def __init__(self):
        self.calls = []
        self.next_id = 1

    def create_context(self, **kwargs):
        raise AssertionError("stateless 模式不应创建 Responses 上下文链")

    def create_response(self, **kwargs):
        self.calls.append(kwargs)
        response_id = f"resp_{self.next_id}"
        self.next_id += 1
        return SimpleNamespace(
            response_id=response_id,
            parsed_json={
                "grading_standard": "按完成度评分。",
                "student_scores": {
                    "张三": {
                        "score": 80,
                        "scoring_criteria": "基本完成。",
                    }
                },
            },
        )


def test_stateless_prepare_does_not_send_previous_response_id():
    llm_client = FakeLLMClient()
    processor = ScoreProcessorV2(
        llm_client=llm_client,
        prepare_model="test-prepare",
        gen_model="test-gen",
        context_mode="stateless",
    )

    processor.initialize_context(
        {
            "题目": {
                "1": {
                    "题干": {"text": ["测试题干"]},
                    "正确答案": "测试答案",
                }
            }
        },
        "homework-1",
    )
    processor.generate_grading_standard(
        {"张三": [{"role": "user", "content": "学生答案"}]},
        1,
    )

    assert llm_client.calls
    assert "previous_response_id" in llm_client.calls[0]
    assert llm_client.calls[0]["previous_response_id"] is None
    assert any(
        item.get("text") == "===== 题目信息与参考答案 ====="
        for item in llm_client.calls[0]["input_content"]
        if isinstance(item, dict)
    )
