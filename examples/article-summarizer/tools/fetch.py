"""原生工具：抓取 URL 正文并转 Markdown。

示例工具代码，展示 agent 包中 `tools/` 目录如何被 DSL 引用：
- agent.yaml 中 `tools.fetch_url.ref = "python://tools.fetch:fetch_url"`
- 加载器按相对路径解析到本文件的 fetch_url 函数

这里只是骨架，实际实现可接 httpx + trafilatura 等。
"""

from __future__ import annotations


def fetch_url(url: str) -> dict:
    """抓取单个 URL 并输出干净 Markdown。

    Args:
        url: 目标网页 URL

    Returns:
        dict with key `markdown`: 抽取后的正文 Markdown
    """
    # 占位实现。真实工程中可用：
    #   resp = httpx.get(url, timeout=30, follow_redirects=True)
    #   md = trafilatura.extract(resp.text, output_format="markdown")
    raise NotImplementedError("示例骨架，需接入真实 HTTP 抓取器")
