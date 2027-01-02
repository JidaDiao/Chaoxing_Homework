from copy import deepcopy

from core.homework import compute_question_fingerprint, normalize_plain_text_answer
from grader.submission_analyzer import analyze_submissions, representative_samples


def paper():
    return {
        "题目": {
            "a": {
                "题干": {"text": ["1. 标准差50 256*256"]},
                "正确答案": "sigma=25\n512×512",
                "correct_images": ["https://a/b?t=1"],
                "max_score": 6,
            },
            "b": {"题干": {"text": ["写出命令"]}},
        },
        "学生回答": {
            str(i): {
                "a": {} if i < 8 else {"text": ["ok"]},
                "b": {}
                if i < 3
                else {"images": ["x"]}
                if i < 8
                else {"text": ["useradd -G"]},
            }
            for i in range(20)
        },
    }


def test_census_thresholds_and_sampling():
    payload = paper()
    q = analyze_submissions(payload)["questions"]
    assert q["a"]["abnormal_blank"] and q["a"]["blank_rate"] == 0.4
    assert set(q["a"]["conflicts"]) == {"标准差", "尺寸"}
    assert q["b"]["format_deviation"] and not q["b"]["abnormal_blank"]
    assert q["b"]["frequent_answers"] == [{"text": "useradd -G", "count": 12}]
    samples = representative_samples(payload["学生回答"], 5)
    assert len(set(samples)) == 5 and "0" in samples
    payload["学生回答"]["3"]["b"] = {}
    q = analyze_submissions(payload)["questions"]
    assert not q["a"]["abnormal_blank"] and not q["b"]["format_deviation"]


def test_identity_and_answer_semantics():
    source = paper()
    other = deepcopy(source)
    a = other["题目"].pop("a")
    a.update(question_id="other", max_score=6.0, correct_images=["https://a/b?t=2"])
    a["题干"]["text"] = ["2、标准差50 256*256"]
    other["题目"]["c"] = a
    assert compute_question_fingerprint(source) == compute_question_fingerprint(other)
    a["correct_images"] = ["https://a/c"]
    assert compute_question_fingerprint(source) != compute_question_fingerprint(other)
    assert (
        len({normalize_plain_text_answer(t) for t in ("A:", "a:", "a", " a", "a ")})
        == 5
    )
