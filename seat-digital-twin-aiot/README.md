# MediaPipe 객체 탐지와 oneM2M 서버 연동을 활용한 강의실 자리 비움 감지 및 마인크래프트 디지털 트윈 시스템

MediaPipe의 경량 온디바이스 객체 탐지 모델(**EfficientDet-Lite0**)로 사람과 학습 소지품 7종을 동시에 판별하고, **oneM2M 표준 IoT 서버(Mobius · nCube · Resource Browser)**를 거쳐 **마인크래프트 가상 학습실 디지털 트윈**에 4단계 좌석 상태와 사석화 경고를 실시간으로 동기화하는 통합 AIoT 시스템입니다.

- **저자**: 신현수 (한신대학교 IT영상콘텐츠학과, `spshin30@hs.ac.kr`), 최현범 (한신대학교 AI·SW대학, `chl917@hs.ac.kr`)
- **지도교수**: 최현범

---

## 1. 시스템 아키텍처

```
[현장 AIoT 디바이스 (ADN-AE)]
  웹캠 입력 ──► aiot_device/seat_monitor.py (MediaPipe EfficientDet-Lite0)
                 • 사람(person) + 학습 소지품 7종 동시 탐지
                 • 4단계 좌석 상태 판별 및 비움 경과 타이머
                 • 원본 영상 미전송 (비식별 JSON 상태 코드만 업로드)
                        │  TAS TCP (127.0.0.1:3105) 또는 HTTP POST
                        ▼
                 ncube/conf.js (AE: SeatTwin-AE / CNT: seat_status, seat_alert_log)
                        │  oneM2M HTTP POST (Port 7579)
                        ▼
[oneM2M IoT 서버 (IN-CSE)]
  Mobius Server (Node.js) ──► MySQL (리소스 트리 저장) / Mosquitto MQTT (1883)
        ├──► oneM2M Resource Browser (SeatTwin-AE 트리 및 JSON 유입 검증)
        └──► minecraft_twin/minecraft_seat_twin.py (HTTP GET /la 폴링)
               • 가상 학습실 자동 생성
               • 4색 상태 블록 실시간 변경 + 발광석(Glowstone) 경고등 + 채팅 알림
```

---

## 2. 저장소 디렉터리 구조

```text
seat-digital-twin-aiot/
├── .gitignore
├── README.md
├── ncube/
│   └── conf.js                     # nCube:Thyme 설정 (AE: SeatTwin-AE, CNT: seat_status, seat_alert_log)
├── aiot_device/
│   ├── requirements.txt            # MediaPipe, OpenCV, Requests 의존성
│   └── seat_monitor.py             # EfficientDet-Lite0 객체 탐지 및 4단계 자리 비움 판별 AIoT 디바이스
└── minecraft_twin/
    ├── requirements.txt            # mcpi, Requests 의존성
    └── minecraft_seat_twin.py      # Mobius /la 폴링 및 마인크래프트 가상 학습실 디지털 트윈 클라이언트
```

> **참고**: MediaPipe 모델 바이너리 파일(`efficientdet_lite0.tflite`)은 `.gitignore`에 제외되어 있으므로, 아래 공식 다운로드 명령어로 내려받아 사용합니다.

---

## 3. 4단계 좌석 상태 판별 및 마인크래프트 디지털 트윈 매핑

| 상태 단계 | 탐지 및 타이머 조건 | Mobius 전송 대상 | 마인크래프트 디지털 트윈 표현 |
| --- | --- | --- | --- |
| **1단계: 빈 좌석** | 사람 X, 소지품 X (타이머 0초) | `seat_status` | 연회색 블록, 발광석 꺼짐, 이용 가능 상태 |
| **2단계: 정상 착석** | 사람 O (소지품 유무 무관) | `seat_status` | 초록색 블록, 발광석 꺼짐, 정상 이용 유지 |
| **3단계: 일시 비움** | 사람 X, 소지품 O (임계치 미만) | `seat_status` | 노란색 블록, 발광석 꺼짐, 경과 타이머 채팅 표시 |
| **4단계: 장시간 경고** | 사람 X, 소지품 O (임계치 초과) | `seat_status` + `seat_alert_log` | 빨간색 블록, 발광석(Glowstone) 점등 및 경고 채팅 출력 |

- **탐지 대상 학습 소지품 7종 (COCO 라벨)**: 가방(`backpack`, `handbag`), 노트북(`laptop`), 책(`book`), 휴대전화(`cell phone`), 컵(`cup`), 물병(`bottle`), 키보드·마우스(`keyboard`, `mouse`)

---

## 4. 설치 및 실행 방법

### 4.1 Mobius 서버 및 nCube:Thyme 실행

1. Mobius 서버(`node mobius.js`, HTTP `7579`, MQTT `1883`)를 실행합니다.
2. 공식 `nCube-Thyme-Nodejs` 루트 폴더에 [`ncube/conf.js`](ncube/conf.js)를 복사하고 `cse.host`를 Mobius 서버 IP로 수정한 뒤 실행합니다.

```bash
node thyme.js
```

실행 후 oneM2M Resource Browser에서 `/Mobius/SeatTwin-AE` 하위에 `seat_status` 및 `seat_alert_log` 컨테이너가 자동 생성되었는지 확인합니다.

### 4.2 MediaPipe 모델 다운로드 및 AIoT 디바이스 실행 (`aiot_device`)

1. `aiot_device/` 폴더로 이동하여 공식 **EfficientDet-Lite0** 모델을 다운로드합니다.

```bash
cd aiot_device

# macOS / Linux / Raspberry Pi (curl)
curl -L -o efficientdet_lite0.tflite \
  https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite
```

Windows PowerShell 환경에서는 아래 명령어를 사용합니다.

```powershell
Invoke-WebRequest `
  -Uri "https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite" `
  -OutFile "efficientdet_lite0.tflite"
```

2. 가상환경 구성 후 `seat_monitor.py`를 실행합니다.

```bash
python -m venv venv
# Linux/macOS: source venv/bin/activate
# Windows:     .\venv\Scripts\activate
pip install -r requirements.txt

# 기본 실행 (nCube 로컬 TAS TCP 소켓 127.0.0.1:3105 연동)
python seat_monitor.py --away-threshold 15

# Mobius 서버로 직접 HTTP POST 전송 시
python seat_monitor.py --transport http --mobius-ip <MOBIUS_SERVER_IP> --away-threshold 15
```

### 4.3 마인크래프트 디지털 트윈 실행 (`minecraft_twin`)

MCPI 호환 마인크래프트(Spigot + RaspberryJuice 플러그인 또는 Minecraft Pi Edition, 기본 포트 `4711`)에 접속한 상태에서 아래 명령어를 실행합니다.

```bash
cd minecraft_twin
python -m venv venv
# Linux/macOS: source venv/bin/activate
# Windows:     .\venv\Scripts\activate
pip install -r requirements.txt

python minecraft_seat_twin.py --mobius-ip <MOBIUS_SERVER_IP> --mc-host 127.0.0.1 --mc-port 4711
```

실행 즉시 플레이어 앞쪽에 가상 학습실이 생성되며, `/Mobius/SeatTwin-AE/seat_status/la` 폴링 결과에 따라 4색 블록, 발광석 경고등, 인게임 채팅 알림이 실시간 동기화됩니다.
