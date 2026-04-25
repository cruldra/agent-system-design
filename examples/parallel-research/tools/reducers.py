"""示例用的 fan_in collect.reduce 自定义合并函数.

当 fan_in.collect.strategy = reduce 时, 运行时会依次对每条分支结果调用:
    acc = reducer(acc, branch_result)

本文件不是 parallel-research 主流程必需的(主流程用的是 strategy: list),
放在这里作为 reduce 策略的参考实现样板.
"""

from __future__ import annotations

from typing import Any


def merge_findings_by_language(acc: dict[str, Any], branch: dict[str, Any]) -> dict[str, Any]:
    """按语言名做去重合并, 后到的覆盖先到的.

    典型使用场景: 多轮调研(同一门语言跑多个调研源), 用这个把结果按 key 合并.

    Args:
        acc: 累加器, 形如 {"Python": {...}, "Rust": {...}}; 首次调用为空 dict.
        branch: 单条分支返回的 findings, 形如 {"language": "Python", ...}.

    Returns:
        合并后的累加器.
    """
    if not isinstance(acc, dict):
        acc = {}
    lang = branch.get("language")
    if lang:
        acc[lang] = branch
    return acc


def concat_markdown(acc: str, branch: dict[str, Any]) -> str:
    """把多条分支的 Markdown 摘要拼成一份大报告.

    Args:
        acc: 已累积的 Markdown 字符串; 首次调用为空字符串.
        branch: 单条分支结果, 约定包含 markdown 字段.

    Returns:
        追加本条分支后的 Markdown.
    """
    piece = branch.get("markdown", "")
    sep = "\n\n---\n\n" if acc else ""
    return f"{acc}{sep}{piece}"
