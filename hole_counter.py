"""
CAD 구멍 카운터 - 핵심 로직
AutoCAD DXF 파일에서 구멍(Circle, 닫힌 Arc, 닫힌 Polyline)을 감지하고 개수를 세는 모듈
AI 사용 없이 순수 기하학적 분석만으로 동작
"""

import ezdxf
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional
from pathlib import Path


@dataclass
class Hole:
    """감지된 구멍 정보"""
    entity_type: str          # CIRCLE, LWPOLYLINE, ARC 등
    center: Tuple[float, float, float]  # 중심 좌표 (x, y, z)
    radius: float             # 반지름
    diameter: float            # 지름
    layer: str                # 레이어 이름
    linetype: str = ""        # 선 유형
    is_through_hole: bool = False  # 관통 구멍 여부 (동일 위치 중복)

    @property
    def diameter_mm(self) -> float:
        return round(self.diameter, 3)

    @property
    def radius_mm(self) -> float:
        return round(self.radius, 3)


@dataclass
class HoleCountResult:
    """구멍 카운팅 결과"""
    file_path: str
    total_holes: int = 0
    circles: int = 0
    closed_polylines: int = 0
    closed_arcs: int = 0
    holes: List[Hole] = field(default_factory=list)
    by_diameter: Dict[float, int] = field(default_factory=dict)
    by_layer: Dict[str, int] = field(default_factory=dict)
    through_holes: int = 0
    errors: List[str] = field(default_factory=list)
    unit: str = "mm"


def _distance_2d(p1, p2) -> float:
    """2D 거리 계산"""
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)


def _is_closed_circular_polyline(entity, tolerance_ratio=0.15) -> Optional[Tuple[Tuple, float]]:
    """
    닫힌 폴리라인이 원형(구멍)인지 판별
    Returns: (center, radius) 또는 None
    
    판별 기준:
    1. 닫힌(closed) 폴리라인이어야 함
    2. 모든 점이 중심으로부터 거의 같은 거리에 있어야 함
    3. 최소 6개 이상의 정점이 있어야 함 (원을 근사하기 위한 최소 정점)
    """
    try:
        # 닫힌 폴리라인인지 확인
        if not entity.closed:
            return None

        # LWPOLYLINE에서 좌표 추출
        if entity.dxftype() == 'LWPOLYLINE':
            points = list(entity.get_points(format='xy'))
        elif entity.dxftype() == 'POLYLINE':
            points = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
        else:
            return None

        if len(points) < 6:
            return None

        # 중심점 계산 (모든 점의 평균)
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        center = (cx, cy)

        # 각 점에서 중심까지의 거리
        distances = [_distance_2d(p, center) for p in points]
        avg_radius = sum(distances) / len(distances)

        if avg_radius < 0.001:  # 너무 작은 것은 무시
            return None

        # 거리 편차 확인 - 모든 점이 중심에서 비슷한 거리에 있는지
        max_deviation = max(abs(d - avg_radius) for d in distances)
        if max_deviation / avg_radius > tolerance_ratio:
            return None

        return (cx, cy, 0), avg_radius

    except Exception:
        return None


def _is_full_circle_arc(entity) -> bool:
    """Arc가 완전한 원(360도)인지 판별"""
    try:
        start = entity.dxf.start_angle
        end = entity.dxf.end_angle

        # 시작각과 끝각의 차이가 360도에 가까운지
        angle_diff = abs(end - start) % 360
        return angle_diff < 1.0 or angle_diff > 359.0
    except Exception:
        return False


def _detect_bulge_circles(entity, tolerance_ratio=0.05) -> Optional[Tuple[Tuple, float]]:
    """
    벌지(bulge) 값이 있는 LWPOLYLINE에서 원 감지
    AutoCAD에서 원을 2개의 반원(bulge=1, bulge=-1 or bulge=1)으로 표현하는 경우
    """
    try:
        if entity.dxftype() != 'LWPOLYLINE':
            return None

        if not entity.closed:
            return None

        points_with_bulge = list(entity.get_points(format='xyb'))

        # 2개의 점 + 벌지로 원을 표현하는 경우 (가장 흔한 케이스)
        if len(points_with_bulge) == 2:
            p1 = points_with_bulge[0]
            p2 = points_with_bulge[1]

            # 두 벌지 값이 모두 ±1에 가까우면 원임
            if abs(abs(p1[2]) - 1.0) < 0.01 and abs(abs(p2[2]) - 1.0) < 0.01:
                cx = (p1[0] + p2[0]) / 2
                cy = (p1[1] + p2[1]) / 2
                radius = _distance_2d((p1[0], p1[1]), (p2[0], p2[1])) / 2
                return (cx, cy, 0), radius

        # 여러 개의 호로 구성된 원 감지
        if len(points_with_bulge) >= 2:
            has_bulge = any(abs(p[2]) > 0.01 for p in points_with_bulge)
            if has_bulge:
                # 모든 점에서 bulge 값이 있으면 원형일 가능성
                all_have_bulge = all(abs(p[2]) > 0.01 for p in points_with_bulge)
                if all_have_bulge:
                    points = [(p[0], p[1]) for p in points_with_bulge]
                    cx = sum(p[0] for p in points) / len(points)
                    cy = sum(p[1] for p in points) / len(points)
                    distances = [_distance_2d(p, (cx, cy)) for p in points]
                    avg_r = sum(distances) / len(distances)
                    if avg_r > 0.001:
                        max_dev = max(abs(d - avg_r) for d in distances)
                        if max_dev / avg_r < tolerance_ratio:
                            return (cx, cy, 0), avg_r

        return None
    except Exception:
        return None


def _find_through_holes(holes: List[Hole], position_tolerance=0.5) -> List[Hole]:
    """
    동일 위치에 동일 크기의 구멍이 있으면 관통 구멍으로 표시
    (다른 레이어에서 같은 위치에 같은 크기 원이 있는 경우)
    """
    for i, h1 in enumerate(holes):
        for j, h2 in enumerate(holes):
            if i >= j:
                continue
            if h1.layer == h2.layer:
                continue
            dist = _distance_2d(h1.center[:2], h2.center[:2])
            if dist < position_tolerance and abs(h1.radius - h2.radius) < 0.1:
                h1.is_through_hole = True
                h2.is_through_hole = True
    return holes


def count_holes(
    file_path: str,
    min_diameter: float = 0.0,
    max_diameter: float = float('inf'),
    layers: Optional[List[str]] = None,
    detect_polyline_holes: bool = True,
    detect_arc_holes: bool = True,
    detect_bulge_holes: bool = True,
    detect_through_holes: bool = True,
    circle_tolerance: float = 0.15,
    group_tolerance: float = 0.1,
) -> HoleCountResult:
    """
    DXF 파일에서 구멍 개수를 세는 메인 함수
    
    Args:
        file_path: DXF 파일 경로
        min_diameter: 최소 지름 필터 (이보다 작은 구멍 무시)
        max_diameter: 최대 지름 필터 (이보다 큰 구멍 무시)
        layers: 특정 레이어만 검색 (None이면 모든 레이어)
        detect_polyline_holes: 닫힌 폴리라인 원형 감지 여부
        detect_arc_holes: 완전 원형 Arc 감지 여부
        detect_bulge_holes: 벌지 기반 원 감지 여부
        detect_through_holes: 관통 구멍 감지 여부
        circle_tolerance: 폴리라인 원형 판별 허용 오차 비율
        group_tolerance: 지름 그룹화 허용 오차
    
    Returns:
        HoleCountResult 객체
    """
    result = HoleCountResult(file_path=file_path)

    # 파일 확장자 확인
    ext = Path(file_path).suffix.lower()
    if ext not in ('.dxf', ''):
        result.errors.append(f"지원하지 않는 파일 형식: {ext} (DXF 파일만 지원합니다)")
        return result

    # DXF 파일 로드
    try:
        doc = ezdxf.readfile(file_path)
    except ezdxf.DXFError as e:
        result.errors.append(f"DXF 파일 읽기 오류: {e}")
        return result
    except FileNotFoundError:
        result.errors.append(f"파일을 찾을 수 없음: {file_path}")
        return result
    except Exception as e:
        result.errors.append(f"파일 로드 오류: {e}")
        return result

    # 단위 감지
    try:
        units = doc.header.get('$INSUNITS', 0)
        unit_map = {0: "unitless", 1: "inches", 2: "feet", 3: "miles",
                    4: "mm", 5: "cm", 6: "m", 7: "km"}
        result.unit = unit_map.get(units, "unknown")
    except Exception:
        result.unit = "unknown"

    msp = doc.modelspace()

    # ============================================
    # 1. CIRCLE 엔티티 검색
    # ============================================
    for entity in msp.query('CIRCLE'):
        try:
            layer = entity.dxf.layer
            if layers and layer not in layers:
                continue

            center = (entity.dxf.center.x, entity.dxf.center.y, entity.dxf.center.z)
            radius = entity.dxf.radius
            diameter = radius * 2

            if diameter < min_diameter or diameter > max_diameter:
                continue

            hole = Hole(
                entity_type="CIRCLE",
                center=center,
                radius=radius,
                diameter=diameter,
                layer=layer,
                linetype=entity.dxf.get('linetype', ''),
            )
            result.holes.append(hole)
            result.circles += 1

        except Exception as e:
            result.errors.append(f"CIRCLE 처리 오류: {e}")

    # ============================================
    # 2. LWPOLYLINE / POLYLINE (닫힌 원형) 검색
    # ============================================
    if detect_polyline_holes:
        for entity in msp.query('LWPOLYLINE'):
            try:
                layer = entity.dxf.layer
                if layers and layer not in layers:
                    continue

                # 벌지 기반 원 감지 (더 정확)
                if detect_bulge_holes:
                    bulge_result = _detect_bulge_circles(entity)
                    if bulge_result:
                        center, radius = bulge_result
                        diameter = radius * 2
                        if min_diameter <= diameter <= max_diameter:
                            hole = Hole(
                                entity_type="LWPOLYLINE(bulge)",
                                center=center,
                                radius=radius,
                                diameter=diameter,
                                layer=layer,
                                linetype=entity.dxf.get('linetype', ''),
                            )
                            result.holes.append(hole)
                            result.closed_polylines += 1
                            continue

                # 일반 닫힌 폴리라인 원형 감지
                circ_result = _is_closed_circular_polyline(entity, circle_tolerance)
                if circ_result:
                    center, radius = circ_result
                    diameter = radius * 2
                    if min_diameter <= diameter <= max_diameter:
                        hole = Hole(
                            entity_type="LWPOLYLINE",
                            center=center,
                            radius=radius,
                            diameter=diameter,
                            layer=layer,
                            linetype=entity.dxf.get('linetype', ''),
                        )
                        result.holes.append(hole)
                        result.closed_polylines += 1

            except Exception as e:
                result.errors.append(f"LWPOLYLINE 처리 오류: {e}")

        # 3D POLYLINE도 검사
        for entity in msp.query('POLYLINE'):
            try:
                layer = entity.dxf.layer
                if layers and layer not in layers:
                    continue

                circ_result = _is_closed_circular_polyline(entity, circle_tolerance)
                if circ_result:
                    center, radius = circ_result
                    diameter = radius * 2
                    if min_diameter <= diameter <= max_diameter:
                        hole = Hole(
                            entity_type="POLYLINE",
                            center=center,
                            radius=radius,
                            diameter=diameter,
                            layer=layer,
                            linetype=entity.dxf.get('linetype', ''),
                        )
                        result.holes.append(hole)
                        result.closed_polylines += 1

            except Exception as e:
                result.errors.append(f"POLYLINE 처리 오류: {e}")

    # ============================================
    # 3. ARC (완전 원) 검색
    # ============================================
    if detect_arc_holes:
        for entity in msp.query('ARC'):
            try:
                layer = entity.dxf.layer
                if layers and layer not in layers:
                    continue

                if _is_full_circle_arc(entity):
                    center = (entity.dxf.center.x, entity.dxf.center.y, entity.dxf.center.z)
                    radius = entity.dxf.radius
                    diameter = radius * 2

                    if min_diameter <= diameter <= max_diameter:
                        hole = Hole(
                            entity_type="ARC",
                            center=center,
                            radius=radius,
                            diameter=diameter,
                            layer=layer,
                            linetype=entity.dxf.get('linetype', ''),
                        )
                        result.holes.append(hole)
                        result.closed_arcs += 1

            except Exception as e:
                result.errors.append(f"ARC 처리 오류: {e}")

    # ============================================
    # 4. 관통 구멍 감지
    # ============================================
    if detect_through_holes:
        _find_through_holes(result.holes)
        result.through_holes = sum(1 for h in result.holes if h.is_through_hole)

    # ============================================
    # 5. 결과 집계
    # ============================================
    result.total_holes = len(result.holes)

    # 지름별 그룹화
    diameter_groups = defaultdict(int)
    for hole in result.holes:
        # 가까운 지름끼리 그룹화
        rounded = round(hole.diameter / group_tolerance) * group_tolerance
        rounded = round(rounded, 3)
        diameter_groups[rounded] += 1
    result.by_diameter = dict(sorted(diameter_groups.items()))

    # 레이어별 그룹화
    layer_groups = defaultdict(int)
    for hole in result.holes:
        layer_groups[hole.layer] += 1
    result.by_layer = dict(sorted(layer_groups.items()))

    return result


def format_result(result: HoleCountResult) -> str:
    """결과를 읽기 쉬운 문자열로 포맷팅"""
    lines = []
    lines.append("=" * 60)
    lines.append("  CAD 구멍 카운터 - 분석 결과")
    lines.append("=" * 60)
    lines.append(f"  파일: {Path(result.file_path).name}")
    lines.append(f"  단위: {result.unit}")
    lines.append("-" * 60)
    lines.append(f"  ★ 총 구멍 개수: {result.total_holes}개")
    lines.append("-" * 60)

    lines.append("\n  [엔티티 유형별]")
    lines.append(f"    Circle(원):            {result.circles}개")
    lines.append(f"    닫힌 Polyline(원형):    {result.closed_polylines}개")
    lines.append(f"    완전 Arc(원호):         {result.closed_arcs}개")

    if result.through_holes > 0:
        lines.append(f"\n    관통 구멍 (추정):       {result.through_holes}개")

    if result.by_diameter:
        lines.append(f"\n  [지름별 분류]")
        for diameter, count in result.by_diameter.items():
            lines.append(f"    Ø{diameter:.3f}: {count}개")

    if result.by_layer:
        lines.append(f"\n  [레이어별 분류]")
        for layer, count in result.by_layer.items():
            lines.append(f"    {layer}: {count}개")

    if result.errors:
        lines.append(f"\n  [경고/오류]")
        for err in result.errors[:10]:
            lines.append(f"    ⚠ {err}")
        if len(result.errors) > 10:
            lines.append(f"    ... 외 {len(result.errors) - 10}건")

    lines.append("\n" + "=" * 60)
    return "\n".join(lines)


def get_hole_details(result: HoleCountResult) -> List[Dict]:
    """각 구멍의 상세 정보를 딕셔너리 리스트로 반환"""
    details = []
    for i, hole in enumerate(result.holes, 1):
        details.append({
            "번호": i,
            "유형": hole.entity_type,
            "중심X": round(hole.center[0], 3),
            "중심Y": round(hole.center[1], 3),
            "반지름": hole.radius_mm,
            "지름": hole.diameter_mm,
            "레이어": hole.layer,
            "관통": "●" if hole.is_through_hole else "",
        })
    return details


# CLI 실행
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("사용법: python hole_counter.py <DXF파일경로> [최소지름] [최대지름]")
        print("예시: python hole_counter.py drawing.dxf")
        print("예시: python hole_counter.py drawing.dxf 5.0 50.0")
        print("\n지원 형식: .dxf (AutoCAD에서 DXF로 저장 후 사용)")
        sys.exit(1)

    fpath = sys.argv[1]
    min_d = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    max_d = float(sys.argv[3]) if len(sys.argv) > 3 else float('inf')

    result = count_holes(fpath, min_diameter=min_d, max_diameter=max_d)
    print(format_result(result))

    if result.total_holes > 0:
        print("\n  [상세 목록]")
        details = get_hole_details(result)
        header = f"  {'번호':>4} | {'유형':<18} | {'중심X':>10} | {'중심Y':>10} | {'지름':>10} | {'레이어':<15} | 관통"
        print(header)
        print("  " + "-" * len(header))
        for d in details:
            print(f"  {d['번호']:>4} | {d['유형']:<18} | {d['중심X']:>10.3f} | {d['중심Y']:>10.3f} | {d['지름']:>10.3f} | {d['레이어']:<15} | {d['관통']}")
