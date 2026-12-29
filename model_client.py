import os
from pathlib import Path

import requests


def call_model(
    messages: list[dict],
    tools: list[dict] | None = None,
    json_output: bool = False,
) -> dict:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        try:
            api_key = (
                Path(r"D:\Dev\config\private\agent-lab-deepseek.key")
                .read_text(encoding="utf-8-sig")
                .strip()
            )
        except OSError:
            raise RuntimeError("无法读取 DeepSeek 本机密钥配置") from None
    if not api_key:
        raise RuntimeError("DeepSeek API Key 未配置或为空")
    payload = {
        "model": "deepseek-flash",
        "messages": messages,
        "thinking": {"type": "disabled"},
        "max_tokens": 512,
        "stream": False,
        "response_format": {"type": "json_object" if json_output else "text"},
    }
    if tools:
        payload["tools"] = tools
    response = requests.post(
        "https://api.deepseek.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=(5, 60),
    )
    response.raise_for_status()
    return response.json()
