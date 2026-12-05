"""Claude 호출 래퍼. API 키가 없거나 실패하면 None을 반환해 '데모 모드'로 동작하게 한다."""
import json
import os
import re

from dotenv import load_dotenv

load_dotenv()


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def _parse_json(text: str):
    """코드블록·앞뒤 설명이 섞여 있어도 첫 JSON만 안전하게 읽는다."""
    text = re.sub(r"```(?:json)?", "", text).strip()
    start = min([i for i in (text.find("["), text.find("{")) if i != -1], default=-1)
    if start == -1:
        return None
    obj, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
    return obj


def ask_json(system: str, user: str, max_tokens: int = 8000):
    """Claude에게 JSON 응답을 요청. 실패하면 None."""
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
        return _parse_json(text)
    except Exception as e:  # 네트워크/키/파싱 오류 → 데모 모드로 대체
        print("[llm] fallback:", e)
        return None