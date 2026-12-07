"""
마인크래프트 가상 학습실 디지털 트윈 클라이언트 (minecraft_seat_twin.py)

- Mobius 서버의 `/Mobius/SeatTwin-AE/seat_status/la` 엔드포인트를 주기적으로 폴링
- 초기 실행 시 마인크래프트 월드에 책상·좌석·상태 표시 블록·상단 경고등이 포함된 가상 학습실 자동 생성
- 4단계 좌석 상태 매핑 (논문 그림 3, 표 2):
  1단계 (빈 좌석)      : 연회색 양털 블록, 상단 발광석 꺼짐(유리)
  2단계 (정상 착석)    : 초록색 양털 블록, 상단 발광석 꺼짐(유리)
  3단계 (일시 비움)    : 노란색 양털 블록, 상단 발광석 꺼짐(유리), 경과 타이머 채팅 표시
  4단계 (장시간 경고)  : 빨간색 양털 블록, 상단 발광석(Glowstone) 점등 + 인게임 경고 채팅 출력
"""

import argparse
import json
import time
from typing import Any, Dict, Optional, Tuple

from mcpi import block
from mcpi.minecraft import Minecraft
import requests

# =========================================================================
# 1. 마인크래프트 4단계 상태 블록 매핑 (WOOL data 값)
# =========================================================================
STAGE_WOOL_DATA = {
    1: 8,   # 연회색 (Light Gray) - 1단계: 빈 좌석
    2: 5,   # 초록색 (Lime/Green) - 2단계: 정상 착석
    3: 4,   # 노란색 (Yellow)     - 3단계: 일시 비움
    4: 14,  # 빨간색 (Red)        - 4단계: 장시간 비움 경고
}


def fetch_latest_seat_status(
    mobius_ip: str,
    mobius_port: int,
    ae_name: str,
    container: str,
) -> Optional[Dict[str, Any]]:
    """Mobius 서버의 /la 리소스에서 최신 좌석 상태 JSON을 조회한다."""
    url = f"http://{mobius_ip}:{mobius_port}/Mobius/{ae_name}/{container}/la"
    headers = {
        "Accept": "application/json",
        "X-M2M-RI": "12345",
        "X-M2M-Origin": f"S{ae_name}",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=3.0)
        if resp.status_code != 200:
            return None
        cin = resp.json().get("m2m:cin", {})
        con = cin.get("con")
        if isinstance(con, str):
            return json.loads(con)
        if isinstance(con, dict):
            return con
        return None
    except (requests.RequestException, ValueError) as exc:
        print(f"[WARN] Mobius 조회 실패: {exc}")
        return None


def build_virtual_study_room(mc: Minecraft, origin: Tuple[int, int, int]) -> Dict[str, Tuple[int, int, int]]:
    """가상 학습실(바닥, 벽, 책상, 의자, 상태 블록, 상단 경고등)을 생성한다."""
    ox, oy, oz = origin

    # 1) 공간 비우기 및 바닥(석재) 생성
    mc.setBlocks(ox - 4, oy, oz - 4, ox + 4, oy + 5, oz + 4, block.AIR.id)
    mc.setBlocks(ox - 4, oy - 1, oz - 4, ox + 4, oy - 1, oz + 4, block.STONE.id)

    # 2) 뒤쪽 및 양옆 유리/석재 벽면
    mc.setBlocks(ox - 4, oy, oz - 4, ox + 4, oy + 4, oz - 4, block.STONE_BRICK.id)
    mc.setBlocks(ox - 4, oy, oz - 4, ox - 4, oy + 4, oz + 4, block.GLASS.id)
    mc.setBlocks(ox + 4, oy, oz - 4, ox + 4, oy + 4, oz + 4, block.GLASS.id)

    # 3) 학습실 책상 (목재 판자) 및 의자 (계단 블록)
    mc.setBlocks(ox - 1, oy, oz - 2, ox + 1, oy, oz - 2, block.WOOD_PLANKS.id)
    mc.setBlock(ox, oy, oz, block.STAIRS_WOOD.id, 2)

    # 4) 좌석 상태 표시 블록 (책상 중앙 위) 및 상단 경고등 (천장 위치)
    status_pos = (ox, oy + 1, oz - 2)
    lamp_pos = (ox, oy + 3, oz - 2)

    mc.setBlock(*status_pos, block.WOOL.id, STAGE_WOOL_DATA[1])
    mc.setBlock(*lamp_pos, block.GLASS.id)

    mc.postToChat("[SeatTwin] 가상 학습실 디지털 트윈이 생성되었습니다.")
    return {"status_pos": status_pos, "lamp_pos": lamp_pos}


def update_seat_visuals(
    mc: Minecraft,
    positions: Dict[str, Tuple[int, int, int]],
    status_code: int,
    away_seconds: float,
    status_changed: bool,
) -> None:
    """수신된 1~4단계 상태에 따라 4색 블록, 발광석 경고등, 채팅 알림을 갱신한다."""
    status_pos = positions["status_pos"]
    lamp_pos = positions["lamp_pos"]

    wool_data = STAGE_WOOL_DATA.get(status_code, 8)
    mc.setBlock(*status_pos, block.WOOL.id, wool_data)

    if status_code == 4:
        # 4단계: 발광석 점등 + 사석화 경고 채팅 알림
        mc.setBlock(*lamp_pos, block.GLOWSTONE_BLOCK.id)
        if status_changed:
            mc.postToChat(
                f"[경고] 장시간 자리 비움! (사석화 의심 - {away_seconds:.0f}초 경과)"
            )
    else:
        # 1~3단계: 경고등 소등(유리)
        mc.setBlock(*lamp_pos, block.GLASS.id)
        if status_code == 3:
            mc.postToChat(f"[안내] 일시 자리 비움 감지 - 경과 시간: {away_seconds:.0f}초")
        elif status_changed and status_code == 2:
            mc.postToChat("[상태] 정상 착석 상태로 복귀했습니다.")
        elif status_changed and status_code == 1:
            mc.postToChat("[상태] 빈 좌석 (이용 가능)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mobius 연동 마인크래프트 좌석 디지털 트윈 클라이언트")
    parser.add_argument("--mobius-ip", default="127.0.0.1", help="Mobius 서버 IP 주소")
    parser.add_argument("--mobius-port", type=int, default=7579, help="Mobius HTTP 포트 (기본값: 7579)")
    parser.add_argument("--ae", default="SeatTwin-AE", help="oneM2M AE 이름 (기본값: SeatTwin-AE)")
    parser.add_argument("--container", default="seat_status", help="조회할 컨테이너명 (기본값: seat_status)")
    parser.add_argument("--mc-host", default="127.0.0.1", help="Minecraft 서버 호스트 (기본값: 127.0.0.1)")
    parser.add_argument("--mc-port", type=int, default=4711, help="MCPI 포트 (기본값: 4711)")
    parser.add_argument("--interval", type=float, default=1.0, help="Mobius /la 폴링 주기(초)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    print(f"[Twin] Connecting to Minecraft ({args.mc_host}:{args.mc_port})...")
    mc = Minecraft.create(args.mc_host, args.mc_port)

    player_pos = mc.player.getTilePos()
    room_origin = (player_pos.x, player_pos.y, player_pos.z - 5)
    positions = build_virtual_study_room(mc, room_origin)
    print(f"[Twin] Virtual study room created at {room_origin}")

    prev_status_code: Optional[int] = None

    print(
        f"[Twin] Polling http://{args.mobius_ip}:{args.mobius_port}/Mobius/{args.ae}/{args.container}/la "
        f"every {args.interval}s..."
    )
    try:
        while True:
            data = fetch_latest_seat_status(
                mobius_ip=args.mobius_ip,
                mobius_port=args.mobius_port,
                ae_name=args.ae,
                container=args.container,
            )
            if data and "status_code" in data:
                status_code = int(data["status_code"])
                away_seconds = float(data.get("away_seconds", 0.0))
                status_changed = status_code != prev_status_code

                update_seat_visuals(
                    mc=mc,
                    positions=positions,
                    status_code=status_code,
                    away_seconds=away_seconds,
                    status_changed=status_changed,
                )
                print(
                    f"[SYNC] Stage {status_code} ({data.get('status_label', '')}) | "
                    f"away={away_seconds:.1f}s | items={data.get('belonging_count', 0)}"
                )
                prev_status_code = status_code

            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[Twin] 마인크래프트 디지털 트윈 동기화를 종료합니다.")


if __name__ == "__main__":
    main()
