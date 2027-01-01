import logging
from .structured import extract_json, request_with_schema
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from openai import OpenAI


@dataclass
class CompletionResult:
    completion_id: str
    output_text: str
    parsed_json: Optional[Dict[str, Any]] = None


class CompletionsClient:
    """LLM client wrapper using Chat Completions API."""

    def __init__(self, api_key: str, base_url: str, default_model: str) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.default_model = default_model
        logging.getLogger("openai").setLevel(logging.ERROR)

    def create_completion(
        self,
        messages: List[Dict[str, Any]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        top_p: float = 1.0,
        presence_penalty: float = 0.0,
        frequency_penalty: float = 0.0,
        json_schema: Optional[dict] = None,
    ) -> CompletionResult:
        """Create a chat completion request."""
        params = dict(
            model=model or self.default_model, messages=messages, temperature=temperature,
            max_tokens=max_tokens, top_p=top_p, presence_penalty=presence_penalty,
            frequency_penalty=frequency_penalty,
        )
        response = request_with_schema(self.client.chat.completions.create, params, json_schema)

        output_text = self._extract_output_text(response)
        parsed_json = self._extract_json(output_text)
        return CompletionResult(
            completion_id=response.id,
            output_text=output_text,
            parsed_json=parsed_json,
        )

    def extract_json_from_response(self, response_content: str) -> Optional[Dict[str, Any]]:
        return self._extract_json(response_content)

    @staticmethod
    def _extract_output_text(response: Any) -> str:
        try:
            return response.choices[0].message.content or ""
        except Exception:
            return ""

    _extract_json = staticmethod(extract_json)
