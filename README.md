# 스마트 병무 언론브리핑 · 모바일 웹(PWA) 배포 패키지

개인 서버(Ubuntu 등)의 IP·도메인을 전혀 노출하지 않고, **GitHub Pages + GitHub Actions**만으로 전 직원이 스마트폰과 PC에서 열람할 수 있는 자동 갱신 언론 브리핑 웹앱 패키지입니다.

## 1. 3분 만에 시작하기

1. **GitHub 새 저장소 만들기:** GitHub에 로그인 후 새 저장소(예: `smart-mma-briefing`)를 만듭니다. *(무료 GitHub 계정에서 GitHub Pages를 쓰려면 저장소를 `Public`으로 설정합니다. 코드와 공개 뉴스 링크만 올라가며 API 키는 절대 포함되지 않습니다.)*
2. **파일 올리기:** 이 압축 파일의 모든 내용(`.github`, `docs`, `collect_briefing.py`, `README.md`)을 저장소 루트에 그대로 업로드합니다.
3. **GitHub Pages 켜기:** 저장소 상단 **`Settings` → `Pages`** 메뉴에서
   - Source: `Deploy from a branch`
   - Branch: `main` / 폴더: `/docs` 선택 후 **Save** 클릭
4. **첫 수집 테스트 실행:** 저장소 상단 **`Actions`** 탭 → **`매일 스마트 병무 언론브리핑 갱신`** → **`Run workflow`** 클릭
5. **직원 공유:** 잠시 후 생성된 주소(`https://<깃허브아이디>.github.io/<저장소이름>/`)를 직원들에게 공유하면, 스마트폰에서 바로 접속하고 **'홈 화면에 추가'**로 앱처럼 쓸 수 있습니다.

## 2. (선택) 네이버 뉴스 API 연결하기

키 없이도 구글 뉴스 RSS만으로 매일 오전 7시 30분 자동 갱신됩니다. 지방 소규모 매체까지 보강하려면:
1. 저장소의 **`Settings` → `Secrets and variables` → `Actions` → `New repository secret`** 클릭
2. 아래 두 개를 등록하면 자동으로 병행 수집되며, 키는 외부에 절대 노출되지 않습니다.
   - `NAVER_CLIENT_ID`
   - `NAVER_CLIENT_SECRET`
