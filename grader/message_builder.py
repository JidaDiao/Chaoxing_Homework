import logging
from typing import Dict, List, Any, Optional
from .interface import IMessageBuilder
from utils import download_image
from concurrent.futures import ThreadPoolExecutor, as_completed

PREPARE_OUTPUT_CONSTRAINTS = """### 输出格式：          
请**严格按照**以下JSON格式输出评分结果：

{
        "student_scores": {
                "张三": {
                        "score": 83,
                        "scoring_criteria": "<根据题目的参考答案和生成的评分标准给出打分依据>"
                },
                "李四": {
                        "score": 64,
                        "scoring_criteria": "<根据题目的参考答案和生成的评分标准给出打分依据>"
                },
                ...
        },
        "grading_standard": "<生成的评分标准>"  
}

**确保**所有学生的姓名和分数以及对应的打分依据都存在！"""

FEW_SHOT_OUTPUT_CONSTRAINTS = """### 输出格式：          
请**严格按照**以下JSON格式输出评分结果：

{
        "student_scores": {
                "张三": {
                        "score": 83,
                        "scoring_criteria": "<根据题目的参考答案和生成的评分标准给出打分依据>"
                }
        }
}           

**确保**学生的姓名作为键分数以及对应的打分依据都存在！"""

class MessageBuilder(IMessageBuilder):
    """消息构建器类，负责构建发送给OpenAI的消息格式

    该类实现了IMessageBuilder接口，提供了创建包含图片的消息列表、
    生成系统提示信息和少样本学习系统提示的功能。

    Attributes:
        prepare_system_prompt (str): 准备阶段的系统提示模板
        few_shot_learning_system_prompt (str): 少样本学习系统提示模板
    """

    def __init__(self, prepare_system_prompt: str, few_shot_learning_system_prompt: str):
        """初始化消息构建器

        Args:
            prepare_system_prompt: 准备阶段的系统提示模板
            few_shot_learning_system_prompt: 少样本学习系统提示模板
        """
        self.prepare_system_prompt = prepare_system_prompt
        self.few_shot_learning_system_prompt = few_shot_learning_system_prompt

    @staticmethod
    def create_student_messages_with_images(homework_data: Dict[str, Any], student_name: str) -> List[Dict[str, Any]]:
        """创建包含图片的消息列表

        为指定学生创建包含文本答案和图片的消息列表，用于后续的评分。
        将学生的文本答案和图片整合成标准的消息格式。

        Args:
            homework_data: 作业数据，包含学生答案和题目信息
            student_name: 学生姓名，用于标识具体学生的答案

        Returns:
            包含学生答案和图片的消息列表，每个元素都是标准的消息格式字典
        """
        student_answers = homework_data["学生回答"][student_name]

        # 构建交错排列的content数组
        content_parts = [
            {
                "type": "text",
                "text": f"{student_name}的作业答案：\n请根据下面提供的题目和对应图片进行评分。"
            }
        ]

        # 收集所有图片URL用于下载
        all_image_urls = []
        image_counter = 0

        # 遍历学生的所有回答
        for question_num, (question, answer) in enumerate(student_answers.items(), 1):
            # 添加问题和文本答案
            answer_text = "\n".join(answer.get("text") or [])
            content_parts.append({
                "type": "text",
                "text": f"\n题目{question_num}：\n学生答案：{answer_text}"
            })

            # 处理学生提交的截图
            if answer.get("images"):
                content_parts.append({
                    "type": "text",
                    "text": f"题目{question_num}对应的学生截图："
                })

                # 为每张图片添加标识和图片内容
                for image_url in answer["images"]:
                    image_counter += 1
                    all_image_urls.append(image_url)

                    # 预留图片位置（稍后会被实际图片替换）
                    content_parts.append({
                        "type": "image_placeholder",
                        "image_url": image_url,
                        "image_id": image_counter
                    })
            else:
                content_parts.append({
                    "type": "text",
                    "text": f"题目{question_num}：学生未提交截图"
                })

            # content_parts.append({
            #     "type": "text",
            #     "text": "---"
            # })

        parts = MessageBuilder._resolve_images(content_parts, all_image_urls, "图")
        return [{"role": "user", "content": parts}]

    @staticmethod
    def _resolve_images(parts, urls, label):
        image_map = MessageBuilder.download_images(urls)
        return [
            part if part["type"] != "image_placeholder" else
            image_map.get(part["image_url"]) or {"type": "text", "text": f"[{label}{part['image_id']}下载失败]"}
            for part in parts
        ]

    @staticmethod
    def download_images(image_urls: List[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        """Download each distinct URL once. Keep failed URLs in the result."""
        images = dict.fromkeys(image_urls)
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(download_image, url): url for url in images}
            for future in as_completed(futures):
                url = futures[future]
                try:
                    data = future.result()
                except Exception as exc:
                    logging.warning("图片下载失败: %s", type(exc).__name__)
                    continue
                if data:
                    images[url] = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}
        return images

    def _build_question_stem(self, homework_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Interleave reference screenshots with their original questions."""
        # 构建交错排列的content数组
        content_parts = [
            {
                "type": "text",
                "text": "题目信息和参考答案：\n请根据以下题目和参考截图进行评分。"
            }
        ]

        # 收集所有图片URL用于下载
        all_image_urls = []
        image_counter = 0

        # 遍历所有题目
        for question_num, (key, value) in enumerate(homework_data["题目"].items(), start=1):
            # 添加题目和正确答案
            content_parts.append({
                "type": "text",
                "text": f"\n题目{question_num}：{key}\n题干：{value['题干']['text']}\n正确答案：{value['正确答案']}"
            })

            # 处理题目的参考截图
            if value['题干'].get('images'):
                content_parts.append({
                    "type": "text",
                    "text": f"题目{question_num}对应的参考截图："
                })

                # 为每张图片添加标识和图片内容
                for image_url in value['题干']['images']:
                    image_counter += 1
                    all_image_urls.append(image_url)

                    # 预留图片位置（稍后会被实际图片替换）
                    content_parts.append({
                        "type": "image_placeholder",
                        "image_url": image_url,
                        "image_id": image_counter
                    })
            else:
                content_parts.append({
                    "type": "text",
                    "text": f"题目{question_num}：无参考截图"
                })

            content_parts.append({
                "type": "text",
                "text": "---"
            })

        return self._resolve_images(content_parts, all_image_urls, "参考图")

    @staticmethod
    def _build_question_stem_text(homework_data: Dict[str, Any]) -> str:
        """构建题干文本用于提示词占位"""
        parts: List[str] = []
        for question_num, (key, value) in enumerate(homework_data.get("题目", {}).items(), start=1):
            stem_value = value.get("题干", {}).get("text", "")
            stem_text = "".join(stem_value) if isinstance(stem_value, list) else str(stem_value)
            correct = value.get("正确答案", "")
            parts.append(
                f"题目{question_num}：{key}\n题干：{stem_text}\n正确答案：{correct}"
            )
        return "\n\n".join(parts)

    def gen_prepare_system_prompt(self, homework_data: Dict[str, Any], number: int) -> List[Dict[str, Any]]:
        """生成系统提示信息

        生成包含题目和评分规则的系统提示信息，用于指导模型进行评分。
        将题目信息和评分规则整合成标准的提示格式。

        Args:
            homework_data: 作业数据，包含题目信息和答案
            number: 需要处理的题目数量

        Returns:
            包含系统提示信息的消息列表，用于模型评分
        """
        final_content_parts = self._build_question_stem(
            homework_data)

        question_stem_text = self._build_question_stem_text(homework_data)
        system_prompt = self.prepare_system_prompt.format(
            question_stem=question_stem_text,
        )
        system_prompt = f"{system_prompt}\n\n{PREPARE_OUTPUT_CONSTRAINTS}"
        if "maximum" in homework_data:
            system_prompt += f"\n以题干标注的各题满分为准，本次评分上限为 {homework_data['maximum']:g} 分。"
        text_content_list = [{"type": "text", "text": system_prompt}]
        messages = [
            {"role": "system", "content": text_content_list},
            {"role": "user", "content": final_content_parts},
        ]
        return messages

    def gen_few_shot_learning_system_prompt(self, homework_data: Dict[str, Any], grading_standard: str) -> List[Dict[str, Any]]:
        """生成少样本学习系统提示

        生成用于少样本学习的系统提示信息，包含题目信息和评分标准。
        整合题目信息和评分标准，生成引导模型进行少样本学习的提示。

        Args:
            homework_data: 作业数据，包含题目信息和答案
            grading_standard: 评分标准，用于指导模型评分

        Returns:
            包含系统提示信息的消息列表，用于模型进行少样本学习
        """
        final_content_parts = self._build_question_stem(
            homework_data)

        question_stem_text = self._build_question_stem_text(homework_data)
        system_prompt = self.few_shot_learning_system_prompt.format(
            question_stem=question_stem_text,
            grading_standard=grading_standard,
        )
        system_prompt = f"{system_prompt}\n\n{FEW_SHOT_OUTPUT_CONSTRAINTS}"
        if "maximum" in homework_data:
            system_prompt += f"\n以题干标注的各题满分为准，本次评分上限为 {homework_data['maximum']:g} 分。"
        text_content_list = [{"type": "text", "text": system_prompt}]
        messages = [
            {"role": "system", "content": text_content_list},
            {"role": "user", "content": final_content_parts},
        ]
        return messages
