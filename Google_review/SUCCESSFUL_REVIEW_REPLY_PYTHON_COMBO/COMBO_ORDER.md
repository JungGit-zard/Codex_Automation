# Google Review Hourly Combo Order

## 강제 실행 원칙

자동화 동작 시 리뷰 워크플로를 다시 해석하지 않는다. 모든 동작은 이미 파이썬 콤보에 설계되어 있으므로, 1시간마다 콤보만 실행한다.

시간마다 실행할 대상은 루트의 `run_documented_08_combo_no_pause.bat` 하나다. 이 wrapper는 `SUCCESSFUL_REVIEW_REPLY_PYTHON_COMBO\08_*.bat`를 호출하고, `08` 진입점은 `09_hourly_review_reply_combo.py --publish`만 실행한다.

성공 실행은 보고하지 않는다. 실패, 중단, 훅 미작동, 스케줄러 누락, 또는 `afterState.publishCount != 0`일 때만 보고한다.

에이전트는 임의로 리뷰를 재해석하거나 브라우저에서 별도 수동 절차를 만들지 않는다.

## 매시간 고정 실행

매시간 자동화는 다음 파일 하나만 실행한다.

```bat
F:\2.The_Weekend_Work\3.Automation\Google_review\SUCCESSFUL_REVIEW_REPLY_PYTHON_COMBO\08_매시간동작_지침확인후_첫페이지답글처리.bat
```

`08` 진입점은 내부적으로 아래 단일 프로그램만 호출한다.

```bat
python 09_hourly_review_reply_combo.py --publish
```

## 09 프로그램 내부 순서

1. `F:\2.The_Weekend_Work\3.Automation\Google_review\review_memory.md` 읽기
2. 세션 리셋 후라면 `review_memory.md`의 최근 2일 작업 확인
3. `F:\2.The_Weekend_Work\3.Automation\Google_review\무조건_최우선_지침.md` 읽기
4. `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_refer.md` 읽기
5. 필요 시 Chrome CDP 실행
6. Google Play Console 리뷰 페이지 진입
7. 열린 리뷰 페이지 1회 새로고침
8. 새로고침 후 스크린샷 저장
9. 첫 페이지의 `답글 게시`, `답변 수정`, `답글 업데이트` 컨트롤 스캔
10. `답글 게시` 컨트롤이 있는 리뷰만 대상화
11. 대상 리뷰의 별점, 리뷰 텍스트, `기기 언어`로 약 200자 답글 생성
12. 빈 답글 블록 또는 `답글 게시` 컨트롤을 직접 클릭
13. 파란 `답글 게시` 버튼이 실제로 나타났는지 확인
14. 답글 입력 후 게시 버튼 클릭
15. 확인 버튼이 있으면 확인 클릭
16. 완료 스크린샷 저장
17. 첫 페이지에 `답글 게시`가 남았는지 재검증
18. 실행 리포트와 DB 저장
19. 실행 요약은 3시간 주기로 `review_memory.md`에 저장

## 완료 기준

- `google_review_hourly_combo_report.json`의 `afterState.publishCount`가 `0`
- 화면에 신규 답글용 파란 `답글 게시` 버튼이 남아 있지 않음
- 대상 리뷰가 `답변 수정` 상태로 바뀜

## 절대 규칙

- 이미 `답변 수정`으로 표시되는 게시 완료 답변은 수정하지 않는다.
- `답글 업데이트` 상태는 자동 수정 대상으로 삼지 않는다.
- 답글은 반드시 리뷰 화면의 `기기 언어`와 같은 언어로 작성한다.
- 답글에 작성자 이름을 붙이지 않고 본문으로 바로 시작한다.
- 모든 대화/작업 요약은 3시간 주기로 `review_memory.md`에 저장한다.
- 자동화 세션이 리셋되면 최근 2일간의 `review_memory.md` 기록을 먼저 확인한다.

## 저장 파일

- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_combo_report.json`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_reply_db.json`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_before.png`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_after.png`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\review_memory.md`
