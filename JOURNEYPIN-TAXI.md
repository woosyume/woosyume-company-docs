# JourneyPin 택시 운임 관리

## 처음 배포할 때

1. JourneyPin에서 `python3 -B scripts/taxi-site/package.py`를 실행하면 최초 설치용 ZIP이 생성됩니다. 이미 받은 ZIP이 있으면 이 단계는 생략합니다.
2. ZIP 내용을 회사 웹사이트 저장소 `woosyume-company-docs` 루트에 풀고, `.github/workflows`, `scripts`, `docs/journeypin/data` 아래의 새 파일을 확인합니다. 기존 docs 폴더는 유지합니다.
3. 변경분을 main에 반영하고 Pages가 배포되면 [운임 버전](https://woosyume.dev/journeypin/data/manifest.json)과 [운임표](https://woosyume.dev/journeypin/data/taxi-fares.json)가 열리는지 확인합니다.

## 운임을 갱신할 때

- GitHub Actions의 **JourneyPin taxi fare review**는 매일 일본 시간 07시 23분에 실행되도록 설정돼 있습니다. 수동 실행도 가능합니다. 첫 실행은 RSS 비교 기준을 저장합니다. 이후 추가되거나 내용이 바뀐 기사는 실행 요약에서 확인합니다. 캐시가 만료되면 기준을 다시 저장합니다.
- [TaxiFare 변경 내역](https://taxifare.org/changes/)은 검토할 항목을 찾는 데 사용합니다. 지역 교통 당국 또는 운수 회사가 공개한 운임을 확인하고, 공식 출처 URL과 함께 웹사이트의 `docs/journeypin/data/taxi-fares.json`을 수정합니다. RSS는 운임표를 직접 변경하지 않습니다.
- 운임은 해당 지역 통화 단위입니다. bounds 순서는 남위 경계, 북위 경계, 서경 경계, 동경 경계의 십진 도수입니다. 남반구와 서반구는 음수입니다. 출발지와 도착지가 모두 포함되는 첫 번째 지역을 사용합니다. included는 기본요금에 포함되는 거리(m), tiers의 until은 출발점부터의 누적 거리(m)입니다. 마지막 구간의 until은 생략합니다. continuous가 true일 때는 거리 비례, 그 외에는 구간 올림으로 계산합니다. 한시 할증은 현재 싱가포르 시간대 전용입니다.
- 저장소 루트에서 `python3 scripts/journeypin_fares.py publish 3`을 실행합니다. 그다음부터 숫자는 이전 fareVersion보다 크게 지정합니다. 이 명령은 로컬에서 JSON을 검증하고 SHA-256을 다시 계산합니다. 두 JSON 파일을 한 커밋으로 배포합니다. 되돌릴 때도 이전 운임을 더 높은 버전으로 발행합니다.
- 앱은 활성화될 때 하루 한 번 버전을 확인합니다. 기존 도시가 누락되거나 형식, 체크섬, 통화 코드 등이 유효하지 않으면 이전 운임표를 유지합니다. 네트워크 연결과 캐시가 모두 없으면 내장 운임표를 사용합니다. 기기에서 요금을 계산하므로 운임 서버에 위치를 보내지 않습니다.

## 배포 전 점검

- 저장소 루트에서 `python3 -B -m unittest discover -s scripts -v`로 운임표와 manifest의 일치 여부, 임시 사본 발행, 모의 RSS 비교 및 실패 시 기준 보존을 확인합니다. 실제 RSS에는 접속하지 않습니다.
- 기존 manifest는 지원 지역과 버전의 비교 기준이므로 삭제하거나 직접 수정하지 않습니다. 발행 후 두 JSON의 변경분을 함께 검토합니다.
- 워크플로 또는 검토 스크립트가 main에 추가되거나 변경되면 자동 실행됩니다. 처음 성공한 실행에서 비교 기준을 저장합니다. 피드 요청이나 검증에 실패하면 캐시 저장 단계를 건너뜁니다.
