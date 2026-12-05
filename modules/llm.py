"""Claude 호출 래퍼. API 키가 없으면 None을 반환해 '데모 모드'로 동작하게 한다."""
import json
import os
import re

from dotenv import load_dotenv

load_dotenv()


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def ask_json(system: str, user: str, max_tokens: int = 2000):
    """Claude에게 JSON 응답을 요청. 실패하면 None."""
    if not available():
        return None
    try:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5"),
            max_tokens=max_tokens,
            system=system + "\n반드시 JSON만 출력하세요.",
            messages=[{"role": "user", "content": user}],
        )
        text = msg.content[0].text
        m = re.search(r"[\[{].*[\]}]", text, flags=re.S)
        return json.loads(m.group(0)) if m else None
    except Exception as e:  # 네트워크/키/파싱 오류 → 데모 모드로 대체
        print("[llm] fallback:", e)
        return None
