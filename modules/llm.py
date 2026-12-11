"""Claude 호출 래퍼. API 키가 없거나 실패하면 None을 반환해 '데모 모드'로 동작하게 한다.

키가 있는데 호출이 실패해 규칙 기반으로 대체된 경우는 track_fallbacks()로 모아
화면에 "AI 호출 실패로 데모 방식으로 작성했습니다" 안내를 띄울 수 있게 한다.
"""
import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar

from dotenv import load_dotenv

load_dotenv()

# 세션(스크립트 실행)마다 따로 기록되도록 모듈 전역 리스트 대신 ContextVar를 쓴다
_fallbacks: ContextVar = ContextVar("llm_fallbacks", default=None)


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


@contextmanager
def track_fallbacks():
    """with 블록 안에서 생긴 AI→규칙 기반 대체를 [{where, reason}] 리스트로 모은다."""
    log = []
    token = _fallbacks.set(log)
    try:
        yield log
    finally:
        _fallbacks.reset(token)


def note_fallback(where: str, reason: str) -> None:
    log = _fallbacks.get()
    if log is not None:
        log.append({"where": where, "reason": reason})
    print(f"[llm] fallback ({where}): {reason}")


def _parse_json(text: str):
    """코드블록·앞뒤 설명이 섞여 있어도 첫 JSON만 안전하게 읽는다."""
    text = re.sub(r"```(?:json)?", "", text).strip()
    start = min([i for i in (text.find("["), text.find("{")) if i != -1], default=-1)
    if start == -1:
        return None
    obj, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
    return obj


def ask_json(system: str, user: str, max_tokens: int = 8000, where: str = "AI 호출"):
    """Claude에게 JSON 응답을 요청. 키가 없거나 실패하면 None (실패는 note_fallback으로 기록)."""
    if not available():
        return None
    try:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"),
            max_tokens=max_tokens,
            system=system + "\n반드시 유효한 JSON만 출력하세요. 문자열 안의 줄바꿈은 \\n, 큰따옴표는 \\\" 로 이스케이프하세요.",
            messages=[{"role": "user", "content": user}],
        )
        if msg.stop_reason == "max_tokens":
            print("[llm] 응답이 길이 제한으로 잘렸습니다")
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        obj = _parse_json(text)
        if obj is None:
            note_fallback(where, "응답에서 JSON을 찾지 못함")
        return obj
    except Exception as e:  # 네트워크/키/파싱 오류 → 데모 모드로 대체 (키 값은 출력하지 않는다)
        note_fallback(where, _reason(e))
        return None


def _reason(e: Exception) -> str:
    """화면에 보여 줄 짧은 실패 원인. 예외 메시지 원문은 화면에 내보내지 않는다."""
    name, msg = type(e).__name__, str(e).lower()
    if "credit balance" in msg:
        return "API 크레딧 부족"
    if name in ("AuthenticationError", "PermissionDeniedError"):
        return "API 키 인증 실패"
    if name == "RateLimitError":
        return "호출 한도 초과"
    if name in ("APIConnectionError", "APITimeoutError"):
        return "네트워크 연결 실패"
    return name