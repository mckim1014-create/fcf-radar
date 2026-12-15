# FCF 레이더

한국·미국 상장사의 **분기 FCF(영업현금흐름 − CAPEX)**를 자동으로 모아서
**흑자전환 · 퀀텀점프 · 적자 급감 · TTM 흑자전환** 시그널을 잡습니다.
그중 **내가 정리한 네러티브에 묶인 종목**이 시그널을 내면 맨 위에 올립니다.

- 숫자(FCF)는 자동으로 갱신됩니다. 매일 새벽 GitHub Actions가 DART·SEC에서 받아와요.
- 네러티브는 `narratives.yaml`에 직접 씁니다. 사이트의 독창적 콘텐츠가 되고, 애드센스 심사에서도 중요해요.
- 결과물은 정적 사이트라 서버 비용 없이 GitHub Pages에 올릴 수 있습니다(무료).

```
config.yaml          사이트 이름·도메인·애드센스·추적 종목
narratives.yaml      네러티브 (직접 작성)
pipeline/            데이터 수집(dart.py, sec.py) · 분기 변환 · 시그널 · 사이트 생성
templates/ static/   화면
.github/workflows/   매일 자동 갱신 + 배포
```

---

## 1. 내 컴퓨터에서 미리보기 (5분)

```bash
pip install -r requirements.txt
python -m pipeline.run demo --no-pretty   # API 키 없이 데모 데이터로 생성
open public/index.html                     # 윈도우는 start public\index.html
```

## 2. 실제 데이터로 돌리기

**키 두 개를 준비하세요 (둘 다 무료)**

| | 어디서 | 넣는 곳 |
|---|---|---|
| OpenDART 인증키 | https://opendart.fss.or.kr → 인증키 신청 (즉시 발급) | `DART_API_KEY` |
| SEC User-Agent | 키는 필요 없고, `"사이트이름 내이메일"` 형태의 문자열 | `SEC_USER_AGENT` |

```bash
export DART_API_KEY=발급받은키
export SEC_USER_AGENT="FCF Radar me@mail.com"
python -m pipeline.run all --no-pretty
```

- 기본값은 **시장 전체 · 2015년부터**예요.
  - 미국: NYSE·나스닥 상장사 약 6천 곳. SEC가 매일 올리는 일괄 파일(companyfacts.zip)을 한 번에 받아요.
  - 한국: 코스피·코스닥 약 2,500곳. 처음 전체를 채우는 데 DART 하루 한도 때문에 **일주일 정도** 걸려요. 그 뒤로는 최근 정기공시(분기·반기·사업보고서)를 낸 회사만 골라서 갱신해요.
- `config.yaml`의 `kr`·`us` 목록은 '먼저 받을 종목'이에요. 네러티브에 넣은 종목도 먼저 받아요.
- GitHub Actions 실행 화면 맨 위 **Summary**에 미국·한국 몇 종목을 갱신했는지, 실패가 있는지 요약이 나와요.

## 3. 인터넷에 올리기 (GitHub Pages, 무료)

1. GitHub에서 새 저장소를 만들고 이 폴더 전체를 올립니다.
2. 저장소 **Settings → Secrets and variables → Actions**에 `DART_API_KEY`와 `SEC_USER_AGENT`를 등록합니다.
3. **Settings → Pages → Source**를 **GitHub Actions**로 선택합니다.
4. **Actions 탭 → "데이터 갱신 및 배포" → Run workflow**를 누릅니다. 몇 분 뒤 사이트가 열립니다.
5. 이후 매일 06:17(KST)에 자동으로 갱신됩니다. `narratives.yaml`을 고쳐서 push하면 바로 다시 배포돼요.

## 4. 도메인 + 애드센스

애드센스는 **내 소유 도메인**이 있어야 승인됩니다(`*.github.io`로는 사실상 어려움).

1. 도메인을 삽니다(가비아·Cloudflare 등에서 연 1~2만 원).
2. GitHub **Settings → Pages → Custom domain**에 도메인을 입력하고, 안내에 따라 DNS를 설정합니다.
3. `config.yaml`의 `site.url`을 실제 도메인으로, `contact_email`을 내 이메일로 바꿉니다.
4. https://adsense.google.com 에 가입하고 사이트를 추가합니다.
5. `config.yaml`에서 `adsense.enabled: true`로 바꾸고 `client`(ca-pub-…)를 입력하면, 심사용 코드와 `ads.txt`가 자동으로 생성됩니다.
6. 승인이 나면 광고 단위 3개(top, in_list, stock_bottom)를 만들고 slot ID를 넣습니다.
7. Google Search Console에 `https://내도메인/sitemap.xml`을 제출합니다. 종목마다 페이지가 하나씩 생겨서 검색 유입을 받을 수 있어요.

**심사 팁:** 숫자만 자동 생성된 사이트는 '가치가 낮은 콘텐츠'로 거절되는 경우가 많습니다.
신청하기 전에 다음을 준비해두세요.

- `narratives.yaml`에 네러티브 10개 이상과 각각의 thesis 문단
- 종목 메모(`notes`)
- 방법론 페이지

이 부분이 이 사이트의 차별점이기도 합니다.

## 관리자 탭 (사이트 안에서 수정)

주소는 `https://내사이트/admin/` 입니다. 사이트 어디에도 링크되지 않고 검색에도 안 잡혀요. `config.yaml`의 `admin.path`를 `admin-7k2q9`처럼 바꿔두는 걸 권장해요.

**할 수 있는 것**
- **네러티브:** 폼으로 추가·수정·삭제·순서 변경
- **파일 업로드:** 내 컴퓨터에서 고친 `narratives.yaml`이나 `config.yaml`을 통째로 업로드 (YAML 문법 검사 후 저장)
- **원본 편집:** 파일 내용을 그대로 고치기
- **배포·데이터 갱신:** 최근 실행 결과 보기, "지금 실행" 버튼

**잠금 방식:** 관리자 화면은 누구나 열 수는 있지만, GitHub 토큰이 없으면 아무것도 저장할 수 없어요. 토큰은 내 브라우저에만 저장돼요.

**토큰 만들기:**
1. github.com → 프로필 → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token
2. Repository access는 **Only select repositories**로 하고 이 저장소만 선택해요.
3. Repository permissions에서 **Contents: Read and write**, **Actions: Read and write**를 켜요.
4. 만들어진 토큰을 관리자 화면에 붙여넣고 **연결**을 누르면 돼요.

공용 PC에서는 쓰지 마시고, 썼다면 "토큰 지우기"를 누르세요.

## 테마 레이더 (주가 × FCF, 나만 보기)

주소는 `사이트주소/admin-mck1014/radar/`예요. 관리자 화면 오른쪽 위 버튼으로도 들어갈 수 있어요.

**하는 일:** 네러티브와 업종별로 주가 흐름(1주·1개월·3개월, 거래량)과 FCF 숫자를 겹쳐서 단계를 판정해요.

| 단계 | 조건 |
|---|---|
| 비약 | 주가↑ · FCF 숫자 없음 |
| 검증 | 주가↑ · 숫자 개선 중 (흑자전환·적자급감 등) |
| 증명 | 주가↑ · TTM FCF 플러스 |
| 숫자 선행 | 주가 잠잠 · 숫자는 좋아지는 중 (시장 미반영 후보) |

**필요한 GitHub Secrets 2개:**
- `DATA_GO_KR_KEY`: 공공데이터포털(data.go.kr)에서 **"금융위원회_주식시세정보"**를 활용신청한 뒤 받는 **일반 인증키(Decoding)**. 자동 승인돼요.
- `RADAR_PASSWORD`: 레이더를 열 때 쓸 비밀번호. 직접 정하면 돼요.

미국 주가는 야후 파이낸스에서 받아서 키가 필요 없어요. 비공식 경로라 가끔 실패할 수 있어요.

**왜 '나만 보기'인가:** 공공데이터포털 주식시세는 공공누리 4유형(상업적 이용 금지·변경 금지)이고, 야후 데이터도 재배포가 금지예요. 그래서 광고가 붙는 공개 사이트에는 싣지 않고 비밀번호로 암호화해요. 나중에 KRX 등에서 상업용 데이터를 정식으로 쓰게 되면 `config.yaml`의 `radar.public`을 `true`로 바꾸면 돼요.

## 5. 매일 하는 일 = 네러티브 관리

```yaml
- id: ess-power
  name: "ESS · AI 전력 인프라"
  status: 검증            # 가능성 → 비약 → 검증 → 증명 → 소멸
  started: "2025-06"
  proven: "2026Q3"        # 숫자로 처음 증명된 분기
  thesis: |
    이 네러티브가 무엇이고, 어떤 숫자가 찍히면 증명인지.
  stocks: [KR-006400, US-VRT]
  notes:
    KR-006400: "26Q3 흑자전환. FCF/영업CF 9% — 아슬아슬"
```

- 네러티브에 넣은 종목은 `config.yaml`의 universe에 없어도 자동으로 추적됩니다.
- 시그널을 조정하려면 `config.yaml`의 `signals` 항목에서 연속 적자 분기 수, 퀀텀점프 배수, 적자 급감 비율을 바꾸세요.

## 시그널 정의

| 시그널 | 조건 | 원글 사례 |
|---|---|---|
| FCF 흑자전환 | 직전 2분기 이상 마이너스 → 이번 분기 플러스 | 삼성SDI 26Q3 −5,103 → +577 |
| 퀀텀점프 | 플러스 상태에서 직전 분기 2배 이상 + 최근 4분기 최고 | 엔비디아 2,663 → 6,059 |
| 적자 급감 (선행) | 마이너스지만 적자가 직전 분기의 30% 이하 | 하이닉스 23Q2 −51,576 → −6,223 |
| TTM 흑자전환 | 최근 4분기 합계가 플러스로 전환 | 한 분기 반짝 거르기 |

시그널의 '질'도 함께 표시합니다.

- **영업현금 주도 / CAPEX 축소 주도**: 투자를 끊어서 만든 FCF인지 구분합니다.
- **영업이익 적자인데 FCF 플러스**: 운전자본·선수금 효과일 가능성을 경고합니다.
- **FCF/영업CF 15% 미만**: '아슬아슬한 흑자'로 표시합니다.

## 알아둘 한계

- 분기 수치는 누적 공시값의 차이로 계산합니다. 정정공시나 회계연도 변경이 있으면 오차가 생길 수 있어요. 크게 튀는 값은 공시 원문으로 확인하세요.
- 한국 CAPEX는 유형자산 취득에 무형자산 취득을 더한 값입니다(`kr_include_intangibles`). FnGuide 등 다른 사이트와 정의가 조금 다를 수 있어요.
- 미국 분기 라벨은 달력 기준입니다. 예를 들어 엔비디아의 FY24 Q2(2023년 7월 말 종료)는 2023Q2로 표시됩니다.
- 금융업(은행·보험)은 FCF 개념이 맞지 않아 결과가 이상하게 나올 수 있어요. 금융업은 universe에서 빼는 걸 권장합니다.

## 테스트

```bash
python tests/test_pipeline.py
```
