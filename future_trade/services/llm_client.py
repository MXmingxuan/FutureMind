"""
MiniMax LLM API 客户端封装

支持通过 prompt 字符串调用 MiniMax API，返回结构化 JSON。
处理 MiniMax-M2.7 的 thinking 块输出。
"""
import json
import logging
import re
import os
from typing import Any

import requests

logger = logging.getLogger(__name__)


def _load_minimax_config():
    """从环境变量或配置文件加载 MiniMax API 配置"""
    # 优先使用环境变量
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN")
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "https://api.minimaxi.com/anthropic")
    model = os.environ.get("ANTHROPIC_MODEL", "MiniMax-M2.7")
    return token, base_url.rstrip("/"), model


class LLMClient:
    """MiniMax API 调用封装"""

    def __init__(
        self,
        api_base: str | None = None,
        model: str | None = None,
        token: str | None = None,
    ):
        if api_base is None or model is None:
            _token, _base, _model = _load_minimax_config()
            self.api_base = (api_base or _base).rstrip("/")
            self.model = model or _model
            self.token = token or _token
        else:
            self.api_base = api_base.rstrip("/")
            self.model = model
            self.token = token

    def analyze_notice(self, prompt: str) -> dict[str, Any]:
        """
        调用 LLM 分析单篇公告，返回结构化 JSON。

        Args:
            prompt: 格式化后的提示词

        Returns:
            dict: 解析后的 JSON 结果

        Raises:
            RuntimeError: API 调用失败或返回非 JSON
        """
        return self._call(prompt)

    def prompt(self, prompt: str, system_prompt: str | None = None) -> dict[str, Any]:
        """
        通用 prompt 接口，返回结构化 JSON。

        Args:
            prompt: 用户 prompt
            system_prompt: 系统 prompt（可选）

        Returns:
            dict: 解析后的 JSON 结果
        """
        return self._call(prompt, system_prompt=system_prompt)

    def _call(self, prompt: str, system_prompt: str | None = None) -> dict[str, Any]:
        """
        实际调用 MiniMax proxy API。

        Args:
            prompt: 用户 prompt
            system_prompt: 系统 prompt（可选）

        Returns:
            dict: 解析后的 JSON
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        # Try Anthropic native /v1/messages endpoint
        anthropic_payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 4096,
        }

        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.token}",
                "anthropic-version": "2023-01-01",
            }
            resp = requests.post(
                f"{self.api_base}/v1/messages",
                json=anthropic_payload,
                timeout=120,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            logger.error(f"LLM API call failed: {e}")
            raise RuntimeError(f"LLM API call failed: {e}") from e

        try:
            # MiniMax returns content as array of {type, text/thinking, ...}
            # Extract text type content
            content_items = data.get("content", [])
            text_content = None
            for item in content_items:
                if item.get("type") == "text":
                    text_content = item.get("text", "")
                    break
            if text_content is None:
                # Fallback: try first item
                text_content = content_items[0].get("text", "") if content_items else ""
            content = text_content
        except (KeyError, IndexError) as e:
            logger.error(f"Unexpected API response format: {data}")
            raise RuntimeError(f"Unexpected API response: {e}") from e

        # 解析 JSON，处理 thinking 块和 markdown 代码块
        result = self._extract_json(content)
        return result

    def _extract_json(self, text: str) -> dict[str, Any]:
        """
        从 LLM 输出中提取 JSON。

        处理：
        1. MiniMax thinking 块：<think>...</think>
        2. Markdown 代码块：```json ... ```
        3. 直接输出的 JSON
        4. 被截断的长 JSON（逐行去除尾部 + 补闭合括号）

        Args:
            text: LLM 原始输出

        Returns:
            dict: 解析后的 JSON

        Raises:
            RuntimeError: 无法从输出中提取 JSON
        """
        # 步骤1：去除 thinking 块
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

        # 步骤2：去除 markdown 代码块
        if text.startswith('```json'):
            text = text[7:]
        elif text.startswith('```'):
            text = text[3:]
        if text.endswith('```'):
            text = text[:-3]
        text = text.strip()

        # 步骤3：尝试直接解析
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 步骤4：逐行去除尾部 + 补闭合括号（处理截断响应）
        lines = text.split('\n')
        for num_remove in range(1, len(lines) + 1):
            candidate_lines = lines[:-num_remove]
            candidate = '\n'.join(candidate_lines).rstrip()

            # 剥掉尾随的空白、逗号
            while candidate and candidate[-1] in ' \t\n,':
                candidate = candidate[:-1].rstrip()

            # 逐步补闭合括号（最多10层）
            for _ in range(10):
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError:
                    pass
                # 加一个闭合
                candidate += '}'

        logger.error(f"Failed to parse JSON from LLM response: {text[:500]}")
        raise RuntimeError(f"LLM returned non-JSON after all recovery attempts\nResponse preview: {text[:500]}")


# 全局单例
_llm_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    """获取全局 LLM 客户端实例"""
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client
