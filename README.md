# Brother Label Print

Brother P-touch 네트워크 라벨 프린터에 간단한 텍스트 라벨을 바로 출력하는 Python CLI/TUI입니다.

이 프로젝트는 `brother-label-printer-bot`에서 검증한 PT-P950NW 래스터 출력 흐름을 CLI용으로 작게 분리한 공개 레포 시작점입니다. 프린터 탐색 결과를 캐시해두면 다음 출력부터 IP를 매번 넣지 않아도 됩니다.

## 지원 범위

- Brother P-touch 계열 네트워크 프린터의 TCP `9100` RAW 출력
- 현재 장착 테이프 폭 상태 조회
- LAN 대역 TCP 탐색과 캐시 저장
- 단일 텍스트 라벨 출력
- Brother `FLe-2511` 케이블 플래그 라벨 출력
- PNG 미리보기 저장

현재 첫 버전은 범용 텍스트 라벨과 FLe 케이블 플래그 라벨에 집중합니다. 서버 자산, 스위치, CSV 일괄 인쇄는 아직 포함하지 않았습니다.

## 설치

macOS와 Linux를 기본 지원합니다. Windows에서는 TUI 실행에 별도 `curses` 호환 패키지가 필요할 수 있지만, 설치형 CLI의 비대화형 명령은 TUI를 import하지 않고 실행됩니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## 사용 예시

대화형 CLI 실행:

```bash
brother-label
```

`brother-label`만 실행하면 방향키로 위아래를 오가며 선택하는 화면이 열립니다. 메인 화면에는 현재 장착된 라벨로 실행 가능한 출력 메뉴, 미리보기 저장, 프린터 상태 확인, 캐시된 프린터 보기, 설정 메뉴가 함께 표시됩니다. 프린터 탐색은 `설정` 화면에서 실행합니다.

설치 전 개발 중에는 레포 루트에서 아래처럼 실행할 수 있습니다.

```bash
./brother-label
```

`src/brother_label_print_cli/`는 실행 파일이 아니라 Python 패키지 폴더입니다.

프린터 탐색:

```bash
brother-label discover
```

탐색 대역을 생략하면 현재 컴퓨터의 IPv4/netmask로 LAN 대역을 계산하고, ARP 캐시에 있는 후보를 먼저 확인한 뒤 필요하면 대역을 훑습니다. 대역을 직접 지정할 수도 있습니다.

```bash
brother-label discover --network 192.168.1.0/24
```

캐시된 기본 프린터 확인:

```bash
brother-label printers
```

텍스트 라벨 출력:

```bash
brother-label print "PDU-A01" --tape 12
```

FLe 케이블 플래그 라벨 출력:

```bash
brother-label cable "CORE01 Gi0/1\nPATCH-24"
```

IP를 직접 지정해 출력:

```bash
brother-label print "서버랙 A-01" --printer 192.168.1.50 --tape 24
```

미리보기 PNG 저장:

```bash
brother-label preview "점검 완료" --output preview.png --tape 24
```

FLe 케이블 플래그 미리보기 저장:

```bash
brother-label cable-preview "CORE01 Gi0/1" --output cable-preview.png
```

프린터 상태 조회:

```bash
brother-label status
```

## 캐시 위치

기본 캐시는 아래 파일에 저장됩니다.

- macOS: `~/Library/Caches/brother-label-print/printers.json`
- Linux: `~/.cache/brother-label-print/printers.json`
- Windows: `%LOCALAPPDATA%\\brother-label-print\\Cache\\printers.json`

환경 변수 `BROTHER_LABEL_CACHE`로 캐시 파일 경로를 직접 지정할 수 있습니다.

## 개발

```bash
pytest
ruff check .
```

## 운영 메모

- 프린터와 같은 네트워크에서 TCP `9100` 접근이 가능해야 합니다.
- 상태 조회는 Brother status frame을 우선 사용하고, 응답이 없거나 불완전하면 시스템의 `snmpget` 명령을 fallback으로 사용합니다. `snmpget`이 없어도 실행은 계속되지만 테이프 폭/매체 타입이 `알 수 없음`으로 표시될 수 있습니다.
- FLe 케이블 플래그는 `45mm x 21mm` 출력 이미지와 21mm/FLe 매체 명령을 사용합니다.
- 이 CLI는 Telegram 봇 설정이나 데이터 저장소에 의존하지 않습니다.
