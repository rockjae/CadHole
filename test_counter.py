"""
테스트용 DXF 파일 생성 후 구멍 카운터 테스트
"""
import ezdxf
from hole_counter import count_holes, format_result, get_hole_details
import math


def create_test_dxf(filepath: str):
    """다양한 유형의 구멍이 포함된 테스트 DXF 파일 생성"""
    doc = ezdxf.new('R2010')
    msp = doc.modelspace()

    # 레이어 생성
    doc.layers.add("HOLES", color=1)
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("BOTTOM", color=3)

    # --- CIRCLE 엔티티 (가장 일반적인 구멍) ---
    # 10mm 지름 구멍 5개
    for i in range(5):
        msp.add_circle(center=(i * 30, 0, 0), radius=5.0, dxfattribs={"layer": "HOLES"})

    # 20mm 지름 구멍 3개
    for i in range(3):
        msp.add_circle(center=(i * 50, 50, 0), radius=10.0, dxfattribs={"layer": "HOLES"})

    # 3mm 지름 구멍 2개
    msp.add_circle(center=(0, 100, 0), radius=1.5, dxfattribs={"layer": "HOLES"})
    msp.add_circle(center=(20, 100, 0), radius=1.5, dxfattribs={"layer": "HOLES"})

    # --- 닫힌 LWPOLYLINE으로 만든 원 (bulge 기반) ---
    # 15mm 지름 원 (2점 + bulge, bulge=1은 반원)
    pline = msp.add_lwpolyline(
        [(100, 0, 0, 0, 1.0), (100, 15, 0, 0, 1.0)],
        format='xyseb',
        dxfattribs={"layer": "HOLES"}
    )
    pline.close()

    # --- 닫힌 LWPOLYLINE으로 만든 원 (다각형 근사) ---
    # 8mm 지름 원을 24개 점으로 근사
    cx, cy, r = 150, 0, 4.0
    n_points = 24
    points = []
    for i in range(n_points):
        angle = 2 * math.pi * i / n_points
        px = cx + r * math.cos(angle)
        py = cy + r * math.sin(angle)
        points.append((px, py))
    pline2 = msp.add_lwpolyline(points, dxfattribs={"layer": "HOLES"})
    pline2.close()

    # --- 관통 구멍 (같은 위치, 다른 레이어) ---
    msp.add_circle(center=(200, 0, 0), radius=6.0, dxfattribs={"layer": "HOLES"})
    msp.add_circle(center=(200, 0, 0), radius=6.0, dxfattribs={"layer": "BOTTOM"})

    # --- 외곽선 (구멍이 아닌 것) ---
    msp.add_line(start=(-50, -50), end=(250, -50), dxfattribs={"layer": "OUTLINE"})
    msp.add_line(start=(250, -50), end=(250, 150), dxfattribs={"layer": "OUTLINE"})
    msp.add_line(start=(250, 150), end=(-50, 150), dxfattribs={"layer": "OUTLINE"})
    msp.add_line(start=(-50, 150), end=(-50, -50), dxfattribs={"layer": "OUTLINE"})

    doc.saveas(filepath)
    print(f"✅ 테스트 DXF 파일 생성됨: {filepath}")


def run_test():
    test_file = "test_holes.dxf"

    # 1. 테스트 DXF 생성
    print("=" * 50)
    print("1. 테스트 DXF 파일 생성...")
    create_test_dxf(test_file)

    # 2. 구멍 카운트 실행
    print("\n2. 구멍 카운트 실행...")
    result = count_holes(test_file)
    print(format_result(result))

    # 3. 상세 목록 출력
    if result.total_holes > 0:
        print("\n3. 상세 목록:")
        details = get_hole_details(result)
        for d in details:
            print(f"   #{d['번호']} | {d['유형']:<18} | 중심({d['중심X']:.1f}, {d['중심Y']:.1f}) | Ø{d['지름']:.3f} | {d['레이어']} | {'관통' if d['관통'] else ''}")

    # 4. 필터 테스트
    print("\n4. 필터 테스트 (지름 5mm ~ 15mm만):")
    result_filtered = count_holes(test_file, min_diameter=5.0, max_diameter=15.0)
    print(f"   필터 적용 결과: {result_filtered.total_holes}개")

    # 5. 검증
    print("\n5. 검증:")
    print(f"   예상: CIRCLE 12개 (5+3+2+2), POLYLINE 원 2개 = 총 14개")
    print(f"   실제: CIRCLE {result.circles}개, POLYLINE {result.closed_polylines}개, ARC {result.closed_arcs}개 = 총 {result.total_holes}개")

    # cleanup
    import os
    os.remove(test_file)
    print(f"\n✅ 테스트 완료. 임시 파일 삭제됨.")


if __name__ == "__main__":
    run_test()
