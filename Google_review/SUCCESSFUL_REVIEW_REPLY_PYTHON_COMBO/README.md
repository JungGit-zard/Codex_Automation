# Successful Review Reply Python Combo

## 강제 실행 원칙

자동화는 리뷰 내용을 새로 해석하지 않는다. 모든 동작은 이미 설계된 파이썬 콤보로만 실행한다.

1시간마다 실행할 대상은 `F:\2.The_Weekend_Work\3.Automation\Google_review\run_documented_08_combo_no_pause.bat` 하나다. 이 wrapper는 `08_*.bat`를 호출하고, `08` 진입점은 `09_hourly_review_reply_combo.py --publish`를 실행한다.

정상 성공은 보고하지 않는다. 실패, 중단, 훅 미작동, 스케줄러 누락, 또는 완료 보고서의 `afterState.publishCount`가 `0`이 아닐 때만 보고한다.

매시간 자동화는 별도 상황파악을 하지 않고 아래 단일 콤보만 실행한다.

```bat
08_매시간동작_지침확인후_첫페이지답글처리.bat
```

내부 실행 순서:

1. `09_hourly_review_reply_combo.py --publish` 실행
2. 루트 기억 파일 `review_memory.md` 확인
3. 세션 리셋 후라면 `review_memory.md`의 최근 2일 작업 확인
4. 루트 지침 파일 `무조건_최우선_지침.md` 확인
5. 답글 작성 지침 `google_review_refer.md` 확인
6. 열린 Google Play Console 리뷰 페이지 진입 및 1회 새로고침
7. 첫 페이지 상태 스크린샷 저장
8. 첫 페이지에서 `답글 게시` 상태인 빈 답글 블록 검색
9. 빈 답글 블록을 직접 클릭해 파란 `답글 게시` 버튼 노출 확인
10. 리뷰의 `기기 언어`를 반드시 확인하고 해당 언어로 약 200자 답글 작성
11. `답글 게시` 및 확인 버튼 처리
12. 완료 스크린샷 저장
13. `답글 게시`가 사라지고 `답변 수정`이 보이는지 검증
14. 실행 요약은 3시간 주기로 `review_memory.md`에 저장

고정 규칙:

- 이미 `답변 수정` 상태인 게시 완료 답변은 절대 수정하지 않는다.
- `답글 업데이트`는 검증 대상으로만 보고 자동 수정하지 않는다.
- 답글은 반드시 리뷰의 `기기 언어`에 맞춰 작성한다.
- 답글 시작부에서 작성자 이름을 부르지 않는다.
- 대화/작업 요약은 3시간 주기로 `review_memory.md`에 저장한다.
- 자동화 세션이 리셋되면 `review_memory.md`의 최근 2일 작업을 먼저 확인한다.

결과 파일:

- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_combo_report.json`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_reply_db.json`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_before.png`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\google_review_hourly_after.png`
- `F:\2.The_Weekend_Work\3.Automation\Google_review\review_memory.md`

수동 점검용 드라이런:

```bat
09_hourly_review_reply_combo_dry_run.bat
```

게시 실행:

```bat
09_hourly_review_reply_combo_publish.bat
```

Windows 작업 스케줄러 등록 파일:

```bat
F:\2.The_Weekend_Work\3.Automation\Google_review\create_hourly_google_review_task.bat
```
