"""Stands in for the OpenAI endpoint: records each request and answers with a prepared title."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class FakeTitleService:
    def __init__(self, answer: str = "", failure: Optional[Exception] = None) -> None:
        self.answer: str = answer
        self.failure: Optional[Exception] = failure
        self.requests: List[Dict[str, Any]] = []

    def post(self, url: str, headers: Dict[str, str], body: Dict[str, Any]) -> Dict[str, Any]:
        self.requests.append({"url": url, "headers": headers, "body": body})
        if self.failure is not None:
            raise self.failure
        return {"choices": [{"message": {"content": self.answer}}]}
