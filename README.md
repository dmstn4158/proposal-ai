# 제안핏 ProposalFit (AI와 프로젝트 관리 팀 과제)

팀장 김은수 / 팀원 김영숙, 아인, 짱

RFP·RFI를 분석하고, 과거 제안서를 근거로 고객 맞춤 초안을 작성합니다.
신규 요구사항(노랑)과 WBS·견적(빨강)은 담당자가 검토·승인해야만 최종 DOCX로 내보낼 수 있습니다.

## 실행
```bash
python -m venv .venv
.venv\Scripts\Activate.ps1      # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # (선택) ANTHROPIC_API_KEY 입력 → Claude 모드
streamlit run app.py
```
화면에서 `샘플 데이터 불러오기` → `분석 및 초안 생성` 순서로 누르세요.

## 동작 모드
- 데모 모드(키 없음): 규칙 기반 분류·템플릿 초안. 인터넷 없이 시연 가능.
- AI 모드(키 있음): Claude가 요구사항 추출과 초안 작성을 수행.

## 한계 (현재 프로토타입)
- 샘플 데이터는 모두 가상입니다. 실제 제안서 대상 정확도는 검증하지 않았습니다.
- 유사도 판단은 단순 문자 bigram 방식입니다. (향후 임베딩 검색으로 개선)
- WBS·견적 수치는 임의 가정 단가입니다.
