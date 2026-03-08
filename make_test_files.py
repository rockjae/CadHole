"""
테스트용 DXF 파일 생성기
다양한 실무 시나리오의 DXF 파일을 만들어 구멍 카운터를 테스트할 수 있습니다.
실행: python make_test_files.py
"""

import ezdxf
import math
import os

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_dxf")


def ensure_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def add_rect(msp, x, y, w, h, layer="OUTLINE"):
    """사각형 외곽선 그리기"""
    msp.add_line((x, y), (x + w, y), dxfattribs={"layer": layer})
    msp.add_line((x + w, y), (x + w, y + h), dxfattribs={"layer": layer})
    msp.add_line((x + w, y + h), (x, y + h), dxfattribs={"layer": layer})
    msp.add_line((x, y + h), (x, y), dxfattribs={"layer": layer})


def add_circle_polyline(msp, cx, cy, r, n_pts=24, layer="0"):
    """폴리라인으로 원 만들기 (다각형 근사)"""
    pts = []
    for i in range(n_pts):
        angle = 2 * math.pi * i / n_pts
        pts.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    pl = msp.add_lwpolyline(pts, dxfattribs={"layer": layer})
    pl.close()
    return pl


def add_bulge_circle(msp, cx, cy, r, layer="0"):
    """벌지로 원 만들기 (2점 + bulge=1)"""
    pl = msp.add_lwpolyline(
        [(cx - r, cy, 0, 0, 1.0), (cx + r, cy, 0, 0, 1.0)],
        format='xyseb',
        dxfattribs={"layer": layer}
    )
    pl.close()
    return pl


# ============================================================
# 1. 기본 플랜지 (볼트 구멍 패턴)
# ============================================================
def create_flange():
    """플랜지: 큰 중심 구멍 + 원형 배열 볼트 구멍"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)
    doc.layers.add("CENTER", color=2)

    # 외곽 원 (Ø200)
    msp.add_circle((0, 0), radius=100, dxfattribs={"layer": "OUTLINE"})

    # 중심 구멍 (Ø50)
    msp.add_circle((0, 0), radius=25, dxfattribs={"layer": "HOLES"})

    # 볼트 구멍 8개 (Ø12, PCD=150)
    pcd_r = 75
    for i in range(8):
        angle = 2 * math.pi * i / 8
        cx = pcd_r * math.cos(angle)
        cy = pcd_r * math.sin(angle)
        msp.add_circle((cx, cy), radius=6, dxfattribs={"layer": "HOLES"})

    # 중심선
    msp.add_line((-110, 0), (110, 0), dxfattribs={"layer": "CENTER"})
    msp.add_line((0, -110), (0, 110), dxfattribs={"layer": "CENTER"})

    path = os.path.join(OUTPUT_DIR, "01_flange_bolt_pattern.dxf")
    doc.saveas(path)
    print(f"  [1] 플랜지 볼트 패턴: {path}")
    print(f"      예상: 외곽Ø200 x1 + 중심Ø50 x1 + 볼트Ø12 x8 = 총 10개")
    return path


# ============================================================
# 2. 브래킷 (다양한 크기 구멍)
# ============================================================
def create_bracket():
    """브래킷: 다양한 크기의 구멍이 혼재"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)

    # 외곽 (200 x 80)
    add_rect(msp, 0, 0, 200, 80, "OUTLINE")

    # M6 볼트 구멍 (Ø6.5) 4개 - 모서리 근처
    for x, y in [(15, 15), (185, 15), (15, 65), (185, 65)]:
        msp.add_circle((x, y), radius=3.25, dxfattribs={"layer": "HOLES"})

    # M10 볼트 구멍 (Ø10.5) 2개 - 중앙
    msp.add_circle((70, 40), radius=5.25, dxfattribs={"layer": "HOLES"})
    msp.add_circle((130, 40), radius=5.25, dxfattribs={"layer": "HOLES"})

    # 큰 관통 구멍 (Ø25) 1개
    msp.add_circle((100, 40), radius=12.5, dxfattribs={"layer": "HOLES"})

    # 작은 핀 구멍 (Ø3) 2개
    msp.add_circle((40, 40), radius=1.5, dxfattribs={"layer": "HOLES"})
    msp.add_circle((160, 40), radius=1.5, dxfattribs={"layer": "HOLES"})

    path = os.path.join(OUTPUT_DIR, "02_bracket_mixed_holes.dxf")
    doc.saveas(path)
    print(f"  [2] 브래킷 혼합: {path}")
    print(f"      예상: Ø3 x2 + Ø6.5 x4 + Ø10.5 x2 + Ø25 x1 = 총 9개")
    return path


# ============================================================
# 3. PCB 스타일 (많은 소형 구멍)
# ============================================================
def create_pcb():
    """PCB: 격자 배열의 소형 구멍 다수"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("BOARD", color=7)
    doc.layers.add("VIA", color=3)
    doc.layers.add("MOUNT", color=1)

    # PCB 외곽 (100 x 60)
    add_rect(msp, 0, 0, 100, 60, "BOARD")

    # 마운팅 홀 (Ø3.2) 4개 - 모서리
    for x, y in [(5, 5), (95, 5), (5, 55), (95, 55)]:
        msp.add_circle((x, y), radius=1.6, dxfattribs={"layer": "MOUNT"})

    # 비아 홀 (Ø0.8) 격자 배열 6x4 = 24개
    for row in range(4):
        for col in range(6):
            cx = 20 + col * 12
            cy = 15 + row * 10
            msp.add_circle((cx, cy), radius=0.4, dxfattribs={"layer": "VIA"})

    # IC 핀 구멍 (Ø1.0) 2열 x 8 = 16개
    for i in range(8):
        msp.add_circle((30 + i * 5, 35), radius=0.5, dxfattribs={"layer": "VIA"})
        msp.add_circle((30 + i * 5, 42), radius=0.5, dxfattribs={"layer": "VIA"})

    path = os.path.join(OUTPUT_DIR, "03_pcb_many_holes.dxf")
    doc.saveas(path)
    print(f"  [3] PCB 다수 구멍: {path}")
    print(f"      예상: 마운트Ø3.2 x4 + 비아Ø0.8 x24 + IC핀Ø1.0 x16 = 총 44개")
    return path


# ============================================================
# 4. 폴리라인 + 벌지 혼합
# ============================================================
def create_polyline_mix():
    """폴리라인과 벌지로 만든 구멍 혼합"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)
    doc.layers.add("PLINE_HOLES", color=5)

    add_rect(msp, 0, 0, 300, 100, "OUTLINE")

    # 일반 Circle 구멍 3개
    msp.add_circle((50, 50), radius=8, dxfattribs={"layer": "HOLES"})
    msp.add_circle((100, 50), radius=8, dxfattribs={"layer": "HOLES"})
    msp.add_circle((150, 50), radius=8, dxfattribs={"layer": "HOLES"})

    # 벌지 원 (Ø16) 2개
    add_bulge_circle(msp, 200, 50, 8, "PLINE_HOLES")
    add_bulge_circle(msp, 250, 50, 8, "PLINE_HOLES")

    # 폴리라인 근사 원 (Ø10) 2개
    add_circle_polyline(msp, 50, 80, 5, 32, "PLINE_HOLES")
    add_circle_polyline(msp, 100, 80, 5, 16, "PLINE_HOLES")

    # 닫힌 사각형 폴리라인 (구멍이 아님 - 원형이 아니므로 감지 안됨)
    sq = msp.add_lwpolyline(
        [(200, 75), (230, 75), (230, 95), (200, 95)],
        dxfattribs={"layer": "OUTLINE"}
    )
    sq.close()

    path = os.path.join(OUTPUT_DIR, "04_polyline_bulge_mix.dxf")
    doc.saveas(path)
    print(f"  [4] 폴리라인 혼합: {path}")
    print(f"      예상: Circle x3 + Bulge원 x2 + Polyline원 x2 = 총 7개")
    print(f"      (닫힌 사각형은 원이 아니므로 제외)")
    return path


# ============================================================
# 5. 관통 구멍 (다중 레이어)
# ============================================================
def create_through_holes():
    """관통 구멍: 같은 위치에 다른 레이어로 중복"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("TOP", color=1)
    doc.layers.add("BOTTOM", color=3)
    doc.layers.add("OUTLINE", color=7)

    add_rect(msp, 0, 0, 150, 80, "OUTLINE")

    # 관통 구멍 (TOP + BOTTOM 동일 위치) 3개
    for x in [30, 75, 120]:
        msp.add_circle((x, 40), radius=5, dxfattribs={"layer": "TOP"})
        msp.add_circle((x, 40), radius=5, dxfattribs={"layer": "BOTTOM"})

    # TOP에만 있는 구멍 (카운터보어 등) 2개
    msp.add_circle((30, 40), radius=9, dxfattribs={"layer": "TOP"})
    msp.add_circle((120, 40), radius=9, dxfattribs={"layer": "TOP"})

    path = os.path.join(OUTPUT_DIR, "05_through_holes.dxf")
    doc.saveas(path)
    print(f"  [5] 관통 구멍: {path}")
    print(f"      예상: 총 8개 (관통Ø10 x3쌍=6개 + 카운터보어Ø18 x2개)")
    print(f"      관통 감지: 6개 (3쌍)")
    return path


# ============================================================
# 6. 대형 판금 - 많은 구멍 + 슬롯
# ============================================================
def create_sheet_metal():
    """판금 부품: 볼트 구멍 패턴 + 다양한 형태"""
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # mm
    msp = doc.modelspace()
    doc.layers.add("OUTLINE", color=7)
    doc.layers.add("HOLES", color=1)
    doc.layers.add("SLOTS", color=5)

    # L자 외곽
    pts = [(0, 0), (400, 0), (400, 150), (200, 150), (200, 300), (0, 300)]
    pl = msp.add_lwpolyline(pts, dxfattribs={"layer": "OUTLINE"})
    pl.close()

    # 하단 볼트 구멍 배열 (Ø9, 5x2 = 10개)
    for row in range(2):
        for col in range(5):
            cx = 40 + col * 80
            cy = 30 + row * 90
            msp.add_circle((cx, cy), radius=4.5, dxfattribs={"layer": "HOLES"})

    # 상단 볼트 구멍 (Ø9, 2x3 = 6개)
    for row in range(3):
        for col in range(2):
            cx = 40 + col * 120
            cy = 165 + row * 40
            msp.add_circle((cx, cy), radius=4.5, dxfattribs={"layer": "HOLES"})

    # 큰 케이블 구멍 (Ø30) 2개
    msp.add_circle((300, 75), radius=15, dxfattribs={"layer": "HOLES"})
    msp.add_circle((100, 230), radius=15, dxfattribs={"layer": "HOLES"})

    # 조절 슬롯 (타원형 - 원이 아니므로 감지 안됨)
    # 양쪽 반원 + 직선으로 표현
    for cy in [50, 100]:
        cx = 350
        # 슬롯은 원이 아니므로 LINE으로만 표현
        msp.add_line((cx - 10, cy - 4), (cx + 10, cy - 4), dxfattribs={"layer": "SLOTS"})
        msp.add_line((cx - 10, cy + 4), (cx + 10, cy + 4), dxfattribs={"layer": "SLOTS"})
        msp.add_arc((cx - 10, cy), radius=4, start_angle=90, end_angle=270, dxfattribs={"layer": "SLOTS"})
        msp.add_arc((cx + 10, cy), radius=4, start_angle=270, end_angle=90, dxfattribs={"layer": "SLOTS"})

    path = os.path.join(OUTPUT_DIR, "06_sheet_metal_large.dxf")
    doc.saveas(path)
    print(f"  [6] 대형 판금: {path}")
    print(f"      예상: Ø9 x16 + Ø30 x2 = 총 18개")
    print(f"      (슬롯은 원이 아니므로 제외)")
    return path


# ============================================================
# 7. 빈 파일 (구멍 없음)
# ============================================================
def create_empty():
    """구멍이 없는 DXF"""
    doc = ezdxf.new('R2010')
    msp = doc.modelspace()
    add_rect(msp, 0, 0, 100, 50)
    msp.add_line((0, 0), (100, 50))
    msp.add_line((100, 0), (0, 50))

    path = os.path.join(OUTPUT_DIR, "07_no_holes.dxf")
    doc.saveas(path)
    print(f"  [7] 구멍 없음: {path}")
    print(f"      예상: 0개")
    return path


# ============================================================
# 실행
# ============================================================
def main():
    ensure_dir()

    print("=" * 60)
    print("  테스트 DXF 파일 생성기")
    print("=" * 60)
    print()

    paths = []
    paths.append(create_flange())
    print()
    paths.append(create_bracket())
    print()
    paths.append(create_pcb())
    print()
    paths.append(create_polyline_mix())
    print()
    paths.append(create_through_holes())
    print()
    paths.append(create_sheet_metal())
    print()
    paths.append(create_empty())

    print()
    print("=" * 60)
    print(f"  총 {len(paths)}개 테스트 파일 생성 완료!")
    print(f"  위치: {OUTPUT_DIR}")
    print("=" * 60)

    # 자동 검증
    print("\n--- 자동 검증 ---\n")
    from hole_counter import count_holes

    expected = {
        "01_flange_bolt_pattern.dxf": 10,
        "02_bracket_mixed_holes.dxf": 9,
        "03_pcb_many_holes.dxf": 44,
        "04_polyline_bulge_mix.dxf": 7,
        "05_through_holes.dxf": 8,
        "06_sheet_metal_large.dxf": 18,
        "07_no_holes.dxf": 0,
    }

    all_ok = True
    for p in paths:
        fname = os.path.basename(p)
        result = count_holes(p)
        exp = expected.get(fname, "?")
        ok = result.total_holes == exp
        mark = "OK" if ok else "FAIL"
        print(f"  [{mark}] {fname}: {result.total_holes}개 (예상: {exp})")
        if not ok:
            all_ok = False

    print()
    if all_ok:
        print("  모든 테스트 통과!")
    else:
        print("  일부 테스트 실패 - 결과를 확인하세요.")
    print()
    print(f"  GUI에서 테스트하려면: CAD_HoleCounter.exe 실행 후")
    print(f"  '{OUTPUT_DIR}' 폴더의 DXF 파일을 열어보세요.")


if __name__ == "__main__":
    main()
