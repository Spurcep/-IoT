"""
MediaPipe EfficientDet-Lite0 기반 강의실 자리 비움 감지 AIoT 디바이스 (seat_monitor.py)

- 온디바이스 객체 탐지: 사람(person) + 학습 소지품 7종(가방, 노트북, 책, 휴대전화, 컵, 물병, 키보드/마우스)
- 4단계 좌석 상태 판별:
  1단계 (EMPTY)           : 사람 X, 소지품 X -> 타이머 0초 초기화
  2단계 (OCCUPIED)        : 사람 O (소지품 유무 무관) -> 정상 착석 유지
  3단계 (TEMP_AWAY)       : 사람 X, 소지품 O (경과 시간 < 임계치) -> 일시 자리 비움
  4단계 (LONG_AWAY_ALERT) : 사람 X, 소지품 O (경과 시간 >= 임계치) -> 장시간 비움 경고(사석화 의심)
- oneM2M 연동:
  - nCube:Thyme 로컬 TAS TCP 소켓(127.0.0.1:3105) 또는 Mobius HTTP REST API 직접 전송 지원
  - 원본 영상은 서버로 전송하지 않고 비식별화된 JSON 상태 코드(1~4)만 업로드
"""

import argparse
from datetime import datetime
import json
import os
import socket
import time
from typing import Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
import requests

# =========================================================================
# 1. 탐지 대상 클래스 및 상태 정의
# =========================================================================
PERSON_CLASS = "person"

# 학습 소지품 7종 (COCO 라벨 매핑: 가방, 노트북, 책, 휴대전화, 컵, 물병, 키보드/마우스)
BELONGING_CLASSES = {
    "backpack",
    "handbag",
    "laptop",
    "book",
    "cell phone",
    "cup",
    "bottle",
    "keyboard",
    "mouse",
}

STATUS_LABELS = {
    1: "EMPTY",
    2: "OCCUPIED",
    3: "TEMP_AWAY",
    4: "LONG_AWAY_ALERT",
}

STATUS_COLORS_BGR = {
    1: (200, 200, 200),  # 연회색: 빈 좌석
    2: (60, 200, 60),    # 초록색: 정상 착석
    3: (0, 210, 255),    # 노란색: 일시 비움
    4: (40, 40, 240),    # 빨간색: 장시간 비움 경고
}


class OneM2MClient:
    """nCube TAS TCP 소켓 또는 Mobius HTTP POST로 contentInstance를 전송한다."""

    def __init__(
        self,
        transport: str = "tas",
        tas_host: str = "127.0.0.1",
        tas_port: int = 3105,
        mobius_ip: str = "127.0.0.1",
        mobius_port: int = 7579,
        ae_name: str = "SeatTwin-AE",
    ) -> None:
        self.transport = transport
        self.tas_host = tas_host
        self.tas_port = tas_port
        self.mobius_base_url = f"http://{mobius_ip}:{mobius_port}/Mobius/{ae_name}"
        self.origin = f"S{ae_name}"
        self.sock: Optional[socket.socket] = None

        if self.transport == "tas":
            self._connect_tas()

    def _connect_tas(self) -> None:
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(3.0)
            self.sock.connect((self.tas_host, self.tas_port))
            print(f"[TAS] Connected to nCube:Thyme ({self.tas_host}:{self.tas_port})")
        except OSError as exc:
            print(f"[WARN] nCube TAS 연결 실패 ({exc}). 이후 전송 시 재연결을 시도합니다.")
            self.sock = None

    def send_cin(self, container: str, payload: Dict) -> bool:
        if self.transport == "tas":
            return self._send_via_tas(container, payload)
        return self._send_via_http(container, payload)

    def _send_via_tas(self, container: str, payload: Dict) -> bool:
        if self.sock is None:
            self._connect_tas()
            if self.sock is None:
                return False

        packet = json.dumps({"ctname": container, "con": payload}, ensure_ascii=False) + "<EOF>"
        try:
            self.sock.sendall(packet.encode("utf-8"))
            return True
        except OSError as exc:
            print(f"[WARN] TAS 전송 오류 ({exc}). 소켓을 재초기화합니다.")
            self.close()
            return False

    def _send_via_http(self, container: str, payload: Dict) -> bool:
        url = f"{self.mobius_base_url}/{container}"
        headers = {
            "Accept": "application/json",
            "X-M2M-RI": str(int(time.time() * 1000)),
            "X-M2M-Origin": self.origin,
            "Content-Type": "application/vnd.onem2m-res+json; ty=4",
        }
        body = {"m2m:cin": {"con": payload}}
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=3.0)
            return resp.status_code in (200, 201)
        except requests.RequestException as exc:
            print(f"[WARN] Mobius HTTP 전송 실패: {exc}")
            return False

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def create_detector(model_path: str, score_threshold: float) -> vision.ObjectDetector:
    """MediaPipe EfficientDet-Lite0 ObjectDetector를 초기화한다."""
    if not os.path.exists(model_path):
        raise FileNotFoundError(
            f"모델 파일을 찾을 수 없습니다: {model_path}\n"
            "README.md의 공식 다운로드 명령어로 efficientdet_lite0.tflite를 받아 주세요."
        )

    base_options = mp_python.BaseOptions(model_asset_path=model_path)
    options = vision.ObjectDetectorOptions(
        base_options=base_options,
        score_threshold=score_threshold,
        max_results=10,
    )
    return vision.ObjectDetector.create_from_options(options)


def analyze_detections(detection_result) -> Tuple[bool, List[str]]:
    """탐지 결과에서 사람 유무와 학습 소지품 목록을 추출한다."""
    person_detected = False
    belongings: List[str] = []

    for detection in detection_result.detections:
        if not detection.categories:
            continue
        category = detection.categories[0]
        label = (category.category_name or "").lower()

        if label == PERSON_CLASS:
            person_detected = True
        elif label in BELONGING_CLASSES:
            belongings.append(label)

    return person_detected, belongings


def evaluate_seat_state(
    person_detected: bool,
    belongings: List[str],
    away_start_time: Optional[float],
    now: float,
    alert_threshold_sec: float,
) -> Tuple[int, Optional[float], float]:
    """4단계 좌석 상태 코드(1~4)와 비움 경과 시간(초)을 판별한다."""
    if person_detected:
        return 2, None, 0.0

    if not belongings:
        return 1, None, 0.0

    # 사람 X, 소지품 O -> 자리 비움 타이머 가동
    if away_start_time is None:
        away_start_time = now

    away_seconds = round(now - away_start_time, 1)
    if away_seconds >= alert_threshold_sec:
        return 4, away_start_time, away_seconds
    return 3, away_start_time, away_seconds


def draw_overlay(
    frame,
    detection_result,
    status_code: int,
    away_seconds: float,
    belongings: List[str],
) -> None:
    """로컬 모니터링 화면에 바운딩 박스와 4단계 좌석 상태를 표시한다."""
    for detection in detection_result.detections:
        if not detection.categories:
            continue
        category = detection.categories[0]
        label = (category.category_name or "").lower()
        if label != PERSON_CLASS and label not in BELONGING_CLASSES:
            continue

        bbox = detection.bounding_box
        x1, y1 = int(bbox.origin_x), int(bbox.origin_y)
        x2, y2 = x1 + int(bbox.width), y1 + int(bbox.height)
        box_color = (60, 220, 60) if label == PERSON_CLASS else (0, 200, 255)

        cv2.rectangle(frame, (x1, y1), (x2, y2), box_color, 2)
        cv2.putText(
            frame,
            f"{label} ({category.score:.2f})",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            box_color,
            2,
        )

    hud_color = STATUS_COLORS_BGR[status_code]
    status_text = f"Stage {status_code}: {STATUS_LABELS[status_code]} | Away: {away_seconds:.1f}s"
    items_text = f"Belongings ({len(belongings)}): {', '.join(belongings) if belongings else 'None'}"

    cv2.rectangle(frame, (10, 10), (540, 78), (20, 20, 20), -1)
    cv2.putText(frame, status_text, (20, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.7, hud_color, 2)
    cv2.putText(frame, items_text, (20, 66), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MediaPipe + oneM2M 강의실 자리 비움 감지 AIoT 디바이스")
    parser.add_argument(
        "--model",
        default=os.path.join(os.path.dirname(__file__), "efficientdet_lite0.tflite"),
        help="EfficientDet-Lite0 .tflite 모델 경로",
    )
    parser.add_argument("--camera", type=int, default=0, help="웹캠 인덱스 (기본값: 0)")
    parser.add_argument("--score-threshold", type=float, default=0.45, help="객체 탐지 최소 신뢰도")
    parser.add_argument(
        "--away-threshold",
        type=float,
        default=15.0,
        help="4단계 장시간 비움 경고 전환 임계 시간(초, 시연 기본값: 15초)",
    )
    parser.add_argument("--send-interval", type=float, default=1.0, help="Mobius 상태 전송 주기(초)")
    parser.add_argument(
        "--transport",
        choices=["tas", "http"],
        default="tas",
        help="전송 방식: tas (nCube 로컬 소켓 3105) 또는 http (Mobius 직접 POST)",
    )
    parser.add_argument("--mobius-ip", default="127.0.0.1", help="Mobius 서버 IP (http 모드용)")
    parser.add_argument("--mobius-port", type=int, default=7579, help="Mobius HTTP 포트")
    parser.add_argument("--no-gui", action="store_true", help="OpenCV 미리보기 창 비활성화 (헤드리스 모드)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    detector = create_detector(args.model, args.score_threshold)
    client = OneM2MClient(
        transport=args.transport,
        mobius_ip=args.mobius_ip,
        mobius_port=args.mobius_port,
    )

    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise RuntimeError(f"카메라(index={args.camera})를 열 수 없습니다.")

    away_start_time: Optional[float] = None
    last_sent_time = 0.0
    prev_status_code: Optional[int] = None

    print("[AIoT] 좌석 모니터링을 시작합니다. 종료하려면 'q' 또는 Ctrl+C를 누르세요.")
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("[WARN] 카메라 프레임을 읽지 못했습니다.")
                time.sleep(0.1)
                continue

            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
            detection_result = detector.detect(mp_image)

            now = time.time()
            person_detected, belongings = analyze_detections(detection_result)
            status_code, away_start_time, away_seconds = evaluate_seat_state(
                person_detected=person_detected,
                belongings=belongings,
                away_start_time=away_start_time,
                now=now,
                alert_threshold_sec=args.away_threshold,
            )

            status_changed = status_code != prev_status_code
            if status_changed or (now - last_sent_time >= args.send_interval):
                payload = {
                    "status_code": status_code,
                    "status_label": STATUS_LABELS[status_code],
                    "person_detected": person_detected,
                    "belonging_count": len(belongings),
                    "belongings": belongings,
                    "away_seconds": away_seconds,
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
                client.send_cin("seat_status", payload)
                print(
                    f"[SEND] seat_status -> Stage {status_code} ({STATUS_LABELS[status_code]}) | "
                    f"person={person_detected}, items={len(belongings)}, away={away_seconds}s"
                )

                # 4단계(장시간 비움 경고) 진입 시 경보 이력 컨테이너에도 기록
                if status_code == 4 and status_changed:
                    alert_payload = {
                        "event": "LONG_AWAY_ALERT",
                        "message": "장시간 자리 비움(사석화 의심) 감지",
                        "away_seconds": away_seconds,
                        "belongings": belongings,
                        "timestamp": payload["timestamp"],
                    }
                    client.send_cin("seat_alert_log", alert_payload)
                    print("[ALERT] seat_alert_log에 사석화 경보 이벤트를 기록했습니다.")

                last_sent_time = now
                prev_status_code = status_code

            if not args.no_gui:
                draw_overlay(frame, detection_result, status_code, away_seconds, belongings)
                cv2.imshow("Seat Digital Twin AIoT Monitor", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        print("\n[AIoT] 모니터링을 종료합니다.")
    finally:
        cap.release()
        if not args.no_gui:
            cv2.destroyAllWindows()
        client.close()


if __name__ == "__main__":
    main()
