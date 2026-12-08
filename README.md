# 내 지원금 찾기

나이, 지역, 소득, 가구 상황을 고르면 정부·지자체 지원 제도 가운데 신청해 볼 만한 것을 추려 주는 웹 앱입니다.

- 데이터: 행정안전부 「대한민국 공공서비스(혜택) 정보」 공개 API (공공데이터포털)
- 화면: `index.html` 한 파일. 서버 없이 `data.json`, `meta.json`을 읽어 브라우저에서 계산합니다.
- 갱신: GitHub Actions가 매일 새벽 `tools/update.py`를 돌려 데이터를 새로 받습니다.

## 처음 설정

1. 저장소 Settings → Secrets and variables → Actions → New repository secret
   이름 `SERVICE_KEY`, 값은 공공데이터포털에서 받은 인증키
2. 저장소 Settings → Pages → Branch를 `main` / `(root)`로 선택

이 앱은 자격을 판정하지 않습니다. 실제 자격과 금액은 각 제도의 정부24 상세 페이지에서 확인해야 합니다.
