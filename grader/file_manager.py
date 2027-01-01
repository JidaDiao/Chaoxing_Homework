import math
import re
import tempfile
from collections import Counter, defaultdict
import os
import json
import glob
import logging
import xlrd
from xlutils.copy import copy
from typing import Dict, Any
from .interface import IFileManager


class FileManager(IFileManager):
    """文件管理器类，负责文件操作，包括读写JSON、Excel等
    
    该类实现了IFileManager接口，提供了保存成绩到Excel文件、
    导入JSON文件和保存JSON文件的功能。
    
    Attributes:
        None
    """
    
    @staticmethod
    def save_grades(scores_to_save: Dict[str, Any], base_dir: str = "", *,
                    student_meta=None, write_grading_comments=True) -> Dict[str, float]:
        """Write an unambiguous ID match, or a unique name if either side lacks an ID."""
        directory = base_dir or os.getcwd()
        files = glob.glob(os.path.join(directory, "*.xls"))
        if len(files) != 1:
            raise ValueError("需要唯一的 Excel 模板文件")
        try:
            workbook = xlrd.open_workbook(files[0], formatting_info=True)
            sheet = workbook.sheet_by_index(0)
            headers = [str(cell).strip().replace("／", "/").replace(" ", "") for cell in sheet.row_values(1)]
        except (xlrd.XLRDError, IndexError) as exc:
            raise ValueError("无法读取 Excel 模板或表头") from exc

        def column(label):
            return next((i for i, header in enumerate(headers) if label in header), None)

        name_col, id_col, grade_col, comment_col = map(column, ("学生姓名", "学号/工号", "分数", "作业批语"))
        if name_col is None or grade_col is None:
            raise ValueError("未找到学生姓名或分数列")

        def identifier(value):
            if isinstance(value, float) and value.is_integer():
                return str(int(value))
            return str(value or "").strip()

        rows = [(row, str(sheet.cell_value(row, name_col)).strip(),
                 identifier(sheet.cell_value(row, id_col)) if id_col is not None else "")
                for row in range(2, sheet.nrows)]
        name_counts = Counter(name for _, name, _ in rows)
        id_counts = Counter(sid for _, _, sid in rows)
        student_meta = student_meta or {}
        by_id, by_name = defaultdict(list), defaultdict(list)
        for key, value in scores_to_save.items():
            item = value if isinstance(value, dict) else {"score": value}
            meta = student_meta.get(key) or {}
            sid = identifier(meta.get("student_id") or item.get("student_id"))
            name = (meta.get("name") or key).strip()
            by_name[name].append((key, sid))
            if sid:
                by_id[sid].append(key)

        updated = copy(workbook)
        target = updated.get_sheet(0)
        written = {}
        for row, name, sid in rows:
            if sid and sid in by_id:
                if id_counts[sid] != 1 or len(by_id[sid]) != 1:
                    continue
                key = by_id[sid][0]
            elif name_counts[name] == 1 and len(by_name[name]) == 1:
                key, expected_id = by_name[name][0]
                if sid and expected_id:
                    continue
            else:
                continue
            value = scores_to_save[key]
            item = value if isinstance(value, dict) else {"score": value}
            grade = item.get("score")
            if item.get("needs_manual_review") or student_meta.get(key, {}).get("needs_manual_review"):
                continue
            if isinstance(grade, bool) or not isinstance(grade, (int, float)) or not math.isfinite(grade):
                continue
            if key in written:
                raise ValueError("同一学生匹配到多行，已停止写入")
            target.write(row, grade_col, grade)
            written[key] = grade
            if write_grading_comments and comment_col is not None and (
                item.get("scoring_criteria") or item.get("clear_comment")
            ):
                comment = re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(item["scoring_criteria"])).strip()
                if comment.startswith(("=", "+", "-", "@")):
                    comment = "'" + comment
                target.write(row, comment_col, comment[:500])

        if not written:
            return written

        # A crash while writing should leave the original template intact.
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            output = os.path.join(staging, "grades.xls")
            updated.save(output)
            os.replace(output, files[0])
        return written

    @staticmethod
    def import_json_file(file_path: str) -> Dict[str, Any]:
        """导入JSON文件
        
        从指定路径导入JSON文件并返回解析后的数据。
        
        Args:
            file_path: JSON文件路径
            
        Returns:
            导入的JSON数据
            
        Raises:
            FileNotFoundError: 当文件不存在时抛出
            json.JSONDecodeError: 当JSON解析失败时抛出
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
            
        try:
            with open(file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
            return data
        except json.JSONDecodeError as e:
            logging.error(f"JSON解析错误: {str(e)}")
            raise
    
    @staticmethod
    def save_json_file(data: Dict[str, Any], file_path: str, indent: int = 4, 
                      sort_keys: bool = True, ensure_ascii: bool = False) -> None:
        """保存JSON文件
        
        将数据保存为JSON文件。
        
        Args:
            data: 需要保存的数据
            file_path: 保存路径
            indent: 缩进空格数
            sort_keys: 是否对键进行排序
            ensure_ascii: 是否确保ASCII编码
            
        Raises:
            IOError: 当文件写入失败时抛出
        """
        try:
            with open(file_path, "w", encoding="utf-8") as json_file:
                json.dump(
                    data,
                    json_file,
                    indent=indent,
                    sort_keys=sort_keys,
                    ensure_ascii=ensure_ascii
                )
            logging.info(f"JSON文件已保存: {file_path}")
        except IOError as e:
            logging.error(f"保存JSON文件时出错: {str(e)}")
            raise

    @staticmethod
    def save_score_results(
        scores: Dict[str, Any],
        file_path: str = "original_student_score.json",
        base_dir: str = "",
    ) -> None:
        """保存评分结果，保持兼容的字段结构"""
        normalized_scores: Dict[str, Dict[str, Any]] = {}
        for name, value in scores.items():
            if isinstance(value, dict):
                score = value.get("score", 0)
                criteria = value.get("scoring_criteria", value.get("criteria", ""))
            else:
                score = value
                criteria = ""
            if isinstance(value, dict) and value.get("needs_manual_review"):
                normalized_scores[name] = {**value, "score": None}
                continue
            if isinstance(score, bool):
                score = 0
            else:
                try:
                    score = float(score)
                except (TypeError, ValueError):
                    score = 0
            normalized_scores[name] = {
                **(value if isinstance(value, dict) else {}),
                "score": score,
                "scoring_criteria": str(criteria or ""),
            }

        target_path = file_path
        if base_dir and not os.path.isabs(file_path):
            target_path = os.path.join(base_dir, file_path)
        FileManager.save_json_file(normalized_scores, target_path)
    
    @staticmethod
    def read_grading_standard(file_path: str = "./评分标准.md", base_dir: str = "") -> str:
        """读取评分标准文件
        
        从指定路径读取评分标准文件内容。
        
        Args:
            file_path: 评分标准文件路径，默认为"./评分标准.md"
            
        Returns:
            评分标准文件内容
            
        Raises:
            FileNotFoundError: 当文件不存在时抛出
        """
        target_path = file_path
        if base_dir and not os.path.isabs(file_path):
            target_path = os.path.join(base_dir, file_path)
        if not os.path.exists(target_path):
            raise FileNotFoundError(f"评分标准文件不存在: {file_path}")
            
        with open(target_path, "r", encoding="utf-8") as f:
            grading_standard = f.read()
        return grading_standard
    
    @staticmethod
    def save_grading_standard(
        grading_standard: str,
        file_path: str = "评分标准.md",
        base_dir: str = "",
    ) -> None:
        """保存评分标准到文件
        
        将评分标准内容保存到指定路径。
        
        Args:
            grading_standard: 评分标准内容
            file_path: 保存路径，默认为"评分标准.md"
        """
        target_path = file_path
        if base_dir and not os.path.isabs(file_path):
            target_path = os.path.join(base_dir, file_path)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(grading_standard)
        logging.info(f"评分标准已保存: {target_path}") 
