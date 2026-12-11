"""샘플 RFP 전체를 '불러오기 → 분석 → 승인 → PPTX'까지 돌리고 결과를 JSON으로 출력한다.

사용법 (프로젝트 폴더에서):
    .venv\\Scripts\\python.exe scripts\\run_sample_tests.py --mode demo   # API 호출 없음
    .venv\\Scripts\\python.exe scripts\\run_sample_tests.py --mode ai     # .env의 키로 실제 Claude 호출 (요금 발생)
결과는 docs/테스트결과.md 표를 채우는 데 쓴다.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["demo", "ai"], default="demo")
parser.add_argument("--out", help="결과 JSON 파일 경로 (기본: 화면 출력)")
args = parser.parse_args()

if args.mode == "demo":
    os.environ["ANTHROPIC_API_KEY"] = ""  # .env보다 먼저 설정 → load_dotenv가 덮어쓰지 않음
os.environ["PROPOSALFIT_DB"] = str(Path(tempfile.mkdtemp()) / "sample_test.db")  # 실제 보관함은 건드리지 않음

from modules import llm  # noqa: E402
from tests.flow import run_flow  # noqa: E402

if args.mode == "ai" and not llm.available():
    sys.exit(".env에 ANTHROPIC_API_KEY가 없어 AI 모드로 돌릴 수 없습니다.")

results = [run_flow(p.stem) for p in sorted((ROOT / "data" / "sample_rfps").glob("*.txt"))]
text = json.dumps(results, ensure_ascii=False, indent=1)
if args.out:
    Path(args.out).write_text(text, encoding="utf-8")
else:
    print(text)
