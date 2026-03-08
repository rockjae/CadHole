"""
CAD 구멍 카운터 - GUI 인터페이스 (v2)
구멍별 색상 구분 시각적 미리보기 + 독립 실행 EXE 지원
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import math
import os
import sys
from pathlib import Path

from hole_counter import count_holes, format_result, get_hole_details, HoleCountResult, Hole


# ── 지름별 색상 팔레트 (최대 20개, 이후 순환) ──
HOLE_COLORS = [
    "#E53935",  # 빨강
    "#1E88E5",  # 파랑
    "#43A047",  # 초록
    "#FB8C00",  # 주황
    "#8E24AA",  # 보라
    "#00ACC1",  # 청록
    "#F4511E",  # 진주황
    "#3949AB",  # 남색
    "#7CB342",  # 연두
    "#D81B60",  # 핑크
    "#00897B",  # 틸
    "#FFB300",  # 금색
    "#5E35B1",  # 딥퍼플
    "#039BE5",  # 하늘
    "#C0CA33",  # 라임
    "#6D4C41",  # 갈색
    "#546E7A",  # 회청
    "#E91E63",  # 로즈
    "#00BFA5",  # 민트
    "#FF6F00",  # 앰버
]


def get_color_for_index(idx: int) -> str:
    return HOLE_COLORS[idx % len(HOLE_COLORS)]


class HolePreviewCanvas:
    """DXF 도면 위에 구멍을 색상별로 시각화하는 캔버스"""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent)

        # 컨트롤 바
        ctrl = tk.Frame(self.frame, bg="#f0f0f0")
        ctrl.pack(fill=tk.X, pady=(0, 2))

        ttk.Button(ctrl, text="+ 확대", command=self._zoom_in).pack(side=tk.LEFT, padx=2)
        ttk.Button(ctrl, text="- 축소", command=self._zoom_out).pack(side=tk.LEFT, padx=2)
        ttk.Button(ctrl, text="전체 보기", command=self._fit_view).pack(side=tk.LEFT, padx=2)

        self.show_numbers_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctrl, text="번호 표시", variable=self.show_numbers_var,
                         command=self._redraw).pack(side=tk.LEFT, padx=10)

        self.show_dims_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctrl, text="지름 표시", variable=self.show_dims_var,
                         command=self._redraw).pack(side=tk.LEFT, padx=2)

        self.highlight_var = tk.StringVar(value="all")
        ttk.Label(ctrl, text="  필터:").pack(side=tk.LEFT)
        self.filter_combo = ttk.Combobox(ctrl, textvariable=self.highlight_var,
                                          state='readonly', width=15)
        self.filter_combo['values'] = ["all"]
        self.filter_combo.pack(side=tk.LEFT, padx=5)
        self.filter_combo.bind("<<ComboboxSelected>>", lambda e: self._redraw())

        # 마우스 위치 표시
        self.coord_var = tk.StringVar(value="")
        ttk.Label(ctrl, textvariable=self.coord_var).pack(side=tk.RIGHT, padx=10)

        # 캔버스
        self.canvas = tk.Canvas(self.frame, bg="white", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # 범례 프레임 (스크롤 가능)
        self.legend_outer = tk.Frame(self.frame, bg="#f5f5f5", relief=tk.GROOVE, bd=2)
        self.legend_outer.pack(fill=tk.X, pady=(4, 0))
        tk.Label(self.legend_outer, text="📋 범례", font=("맑은 고딕", 12, "bold"),
                 bg="#f5f5f5", fg="#333").pack(anchor=tk.W, padx=10, pady=(6, 2))
        self.legend_frame = tk.Frame(self.legend_outer, bg="#f5f5f5")
        self.legend_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        # 상태
        self.holes = []
        self.dxf_entities = []
        self.diameter_color_map = {}
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.drag_start = None

        # 이벤트 바인딩
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<Motion>", self._on_mouse_move)
        self.canvas.bind("<Configure>", lambda e: self._fit_view() if self.holes else None)
        self.canvas.bind("<ButtonPress-3>", self._on_right_click)

    def set_data(self, result: HoleCountResult, dxf_path: str = None):
        """분석 결과 데이터 설정"""
        self.holes = result.holes
        self.dxf_entities = []

        # DXF에서 외곽선 읽기 - 배경으로 표시
        if dxf_path and os.path.exists(dxf_path):
            try:
                import ezdxf
                doc = ezdxf.readfile(dxf_path)
                msp = doc.modelspace()
                for e in msp:
                    etype = e.dxftype()
                    if etype == 'LINE':
                        self.dxf_entities.append({
                            'type': 'line',
                            'start': (e.dxf.start.x, e.dxf.start.y),
                            'end': (e.dxf.end.x, e.dxf.end.y),
                        })
                    elif etype == 'ARC':
                        self.dxf_entities.append({
                            'type': 'arc',
                            'center': (e.dxf.center.x, e.dxf.center.y),
                            'radius': e.dxf.radius,
                            'start_angle': e.dxf.start_angle,
                            'end_angle': e.dxf.end_angle,
                        })
                    elif etype in ('LWPOLYLINE', 'POLYLINE'):
                        try:
                            if etype == 'LWPOLYLINE':
                                pts = list(e.get_points(format='xy'))
                            else:
                                pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
                            if pts:
                                self.dxf_entities.append({
                                    'type': 'polyline',
                                    'points': pts,
                                    'closed': getattr(e, 'closed', False),
                                })
                        except Exception:
                            pass
            except Exception:
                pass

        # 지름별 색상 매핑
        unique_diams = sorted(set(round(h.diameter, 2) for h in self.holes))
        self.diameter_color_map = {}
        for i, d in enumerate(unique_diams):
            self.diameter_color_map[d] = get_color_for_index(i)

        # 필터 콤보 업데이트
        filter_vals = ["all"] + [f"Ø{d:.2f}" for d in unique_diams]
        self.filter_combo['values'] = filter_vals
        self.highlight_var.set("all")

        # 범례 업데이트 (그리드 레이아웃, 큰 크기)
        for w in self.legend_frame.winfo_children():
            w.destroy()

        cols_per_row = 4  # 한 줄에 4개씩
        col = 0
        row = 0
        for diam, color in self.diameter_color_map.items():
            count = sum(1 for h in self.holes if round(h.diameter, 2) == diam)
            item = tk.Frame(self.legend_frame, bg="#f5f5f5", padx=4, pady=3)
            item.grid(row=row, column=col, sticky=tk.W, padx=(0, 16), pady=2)

            swatch = tk.Canvas(item, width=22, height=22, bg=color,
                               highlightthickness=2, highlightbackground="#666")
            swatch.pack(side=tk.LEFT, padx=(0, 6))

            tk.Label(item, text=f"Ø{diam:.2f}  —  {count}개",
                     font=("맑은 고딕", 11), bg="#f5f5f5", fg="#222").pack(side=tk.LEFT)

            col += 1
            if col >= cols_per_row:
                col = 0
                row += 1

        self._fit_view()

    def _world_to_screen(self, wx, wy):
        sx = wx * self.scale + self.offset_x
        sy = -wy * self.scale + self.offset_y
        return sx, sy

    def _screen_to_world(self, sx, sy):
        wx = (sx - self.offset_x) / self.scale
        wy = -(sy - self.offset_y) / self.scale
        return wx, wy

    def _fit_view(self):
        if not self.holes and not self.dxf_entities:
            return

        cw = self.canvas.winfo_width() or 600
        ch = self.canvas.winfo_height() or 400

        all_x, all_y = [], []
        for h in self.holes:
            all_x.extend([h.center[0] - h.radius, h.center[0] + h.radius])
            all_y.extend([h.center[1] - h.radius, h.center[1] + h.radius])
        for e in self.dxf_entities:
            if e['type'] == 'line':
                all_x.extend([e['start'][0], e['end'][0]])
                all_y.extend([e['start'][1], e['end'][1]])
            elif e['type'] == 'arc':
                all_x.extend([e['center'][0] - e['radius'], e['center'][0] + e['radius']])
                all_y.extend([e['center'][1] - e['radius'], e['center'][1] + e['radius']])
            elif e['type'] == 'polyline':
                for p in e['points']:
                    all_x.append(p[0])
                    all_y.append(p[1])

        if not all_x:
            return

        min_x, max_x = min(all_x), max(all_x)
        min_y, max_y = min(all_y), max(all_y)
        w = max_x - min_x or 1
        h = max_y - min_y or 1

        margin = 60
        self.scale = min((cw - 2 * margin) / w, (ch - 2 * margin) / h)
        cx_world = (min_x + max_x) / 2
        cy_world = (min_y + max_y) / 2
        self.offset_x = cw / 2 - cx_world * self.scale
        self.offset_y = ch / 2 + cy_world * self.scale
        self._redraw()

    def _redraw(self):
        self.canvas.delete("all")

        filter_val = self.highlight_var.get()
        filter_diam = None
        if filter_val != "all":
            try:
                filter_diam = float(filter_val.replace("Ø", ""))
            except ValueError:
                pass

        # 1) 배경 DXF 엔티티
        for e in self.dxf_entities:
            if e['type'] == 'line':
                x1, y1 = self._world_to_screen(*e['start'])
                x2, y2 = self._world_to_screen(*e['end'])
                self.canvas.create_line(x1, y1, x2, y2, fill="#CCCCCC", width=1)
            elif e['type'] == 'polyline':
                if len(e['points']) >= 2:
                    coords = []
                    for p in e['points']:
                        sx, sy = self._world_to_screen(*p)
                        coords.extend([sx, sy])
                    if e.get('closed') and len(e['points']) >= 3:
                        self.canvas.create_polygon(coords, outline="#CCCCCC", fill="", width=1)
                    else:
                        self.canvas.create_line(coords, fill="#CCCCCC", width=1)

        # 2) 구멍 그리기
        show_nums = self.show_numbers_var.get()
        show_dims = self.show_dims_var.get()

        for i, hole in enumerate(self.holes):
            diam_key = round(hole.diameter, 2)
            color = self.diameter_color_map.get(diam_key, "#999999")

            if filter_diam is not None and abs(diam_key - filter_diam) > 0.01:
                faded = "#E8E8E8"
                cx, cy = self._world_to_screen(hole.center[0], hole.center[1])
                r = max(hole.radius * self.scale, 3)
                self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                         outline=faded, width=1, dash=(2, 4))
                continue

            cx, cy = self._world_to_screen(hole.center[0], hole.center[1])
            r = max(hole.radius * self.scale, 4)

            light_fill = self._lighten_color(color, 0.82)
            self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                     outline=color, fill=light_fill, width=2.5,
                                     tags=f"hole_{i}")

            # 관통 구멍 이중 원
            if hole.is_through_hole:
                r2 = r * 0.7
                self.canvas.create_oval(cx - r2, cy - r2, cx + r2, cy + r2,
                                         outline=color, fill="", width=1.5, dash=(3, 3))

            # 중심 십자
            cs = max(3, r * 0.25)
            self.canvas.create_line(cx - cs, cy, cx + cs, cy, fill=color, width=1)
            self.canvas.create_line(cx, cy - cs, cx, cy + cs, fill=color, width=1)

            # 번호
            if show_nums:
                fs = max(7, min(12, int(r * 0.55)))
                self.canvas.create_text(cx, cy - r - 10, text=f"#{i + 1}",
                                         font=("맑은 고딕", fs, "bold"), fill=color)

            # 지름
            if show_dims:
                fs = max(6, min(10, int(r * 0.45)))
                self.canvas.create_text(cx, cy + r + 10, text=f"Ø{hole.diameter:.2f}",
                                         font=("Consolas", fs), fill="#555")

    def _lighten_color(self, hex_color: str, factor: float) -> str:
        hex_color = hex_color.lstrip('#')
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        r = int(r + (255 - r) * factor)
        g = int(g + (255 - g) * factor)
        b = int(b + (255 - b) * factor)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _zoom_in(self):
        self.scale *= 1.3
        self._redraw()

    def _zoom_out(self):
        self.scale /= 1.3
        self._redraw()

    def _on_mousewheel(self, event):
        factor = 1.15 if event.delta > 0 else 1 / 1.15
        mx, my = event.x, event.y
        wx, wy = self._screen_to_world(mx, my)
        self.scale *= factor
        new_sx, new_sy = self._world_to_screen(wx, wy)
        self.offset_x += mx - new_sx
        self.offset_y += my - new_sy
        self._redraw()

    def _on_drag_start(self, event):
        self.drag_start = (event.x, event.y)

    def _on_drag(self, event):
        if self.drag_start:
            dx = event.x - self.drag_start[0]
            dy = event.y - self.drag_start[1]
            self.offset_x += dx
            self.offset_y += dy
            self.drag_start = (event.x, event.y)
            self._redraw()

    def _on_mouse_move(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        self.coord_var.set(f"X: {wx:.2f}  Y: {wy:.2f}")

    def _on_right_click(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        closest = None
        min_dist = float('inf')
        for i, h in enumerate(self.holes):
            d = math.sqrt((wx - h.center[0]) ** 2 + (wy - h.center[1]) ** 2)
            if d < h.radius * 1.5 and d < min_dist:
                min_dist = d
                closest = (i, h)
        if closest:
            idx, hole = closest
            info = (f"구멍 #{idx + 1}\n"
                    f"유형: {hole.entity_type}\n"
                    f"중심: ({hole.center[0]:.3f}, {hole.center[1]:.3f})\n"
                    f"지름: Ø{hole.diameter:.3f}\n"
                    f"레이어: {hole.layer}\n"
                    f"{'관통 구멍' if hole.is_through_hole else ''}")
            messagebox.showinfo(f"구멍 #{idx + 1} 정보", info)


class CADHoleCounterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("CAD 구멍 카운터 v2.0")
        self.root.geometry("1100x800")
        self.root.minsize(900, 650)

        try:
            if getattr(sys, 'frozen', False):
                base = sys._MEIPASS
            else:
                base = os.path.dirname(__file__)
            icon_path = os.path.join(base, 'icon.ico')
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception:
            pass

        self.style = ttk.Style()
        self.style.theme_use('clam')

        self.BG = "#f5f5f5"
        self.ACCENT = "#1565C0"
        self.root.configure(bg=self.BG)

        self.result: HoleCountResult = None
        self.file_paths: list = []
        self._build_ui()

    def _build_ui(self):
        # ===== 타이틀 =====
        title_frame = tk.Frame(self.root, bg=self.ACCENT, height=50)
        title_frame.pack(fill=tk.X)
        title_frame.pack_propagate(False)

        tk.Label(title_frame, text="  CAD 구멍 카운터",
                 font=("맑은 고딕", 16, "bold"), bg=self.ACCENT, fg="white"
                 ).pack(side=tk.LEFT, padx=10, pady=8)
        tk.Label(title_frame, text="DXF 지원 | AI 미사용 | v2.2",
                 font=("맑은 고딕", 9), bg=self.ACCENT, fg="#90CAF9"
                 ).pack(side=tk.RIGHT, padx=15)

        # ===== 파일 + 옵션 =====
        top = tk.Frame(self.root, bg=self.BG)
        top.pack(fill=tk.X, padx=12, pady=8)

        file_frame = ttk.LabelFrame(top, text=" 파일 ", padding=6)
        file_frame.pack(fill=tk.X, pady=(0, 4))
        self.file_var = tk.StringVar(value="DXF 파일을 선택하세요...")
        ttk.Entry(file_frame, textvariable=self.file_var, state='readonly',
                  font=("맑은 고딕", 9)).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(file_frame, text="파일 선택", command=self._browse_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(file_frame, text="여러 파일", command=self._browse_files).pack(side=tk.LEFT, padx=2)

        opt = tk.Frame(top, bg=self.BG)
        opt.pack(fill=tk.X)

        tk.Label(opt, text="최소Ø:", font=("맑은 고딕", 9), bg=self.BG).pack(side=tk.LEFT)
        self.min_diam_var = tk.StringVar(value="0")
        ttk.Entry(opt, textvariable=self.min_diam_var, width=8).pack(side=tk.LEFT, padx=(2, 10))
        tk.Label(opt, text="최대Ø:", font=("맑은 고딕", 9), bg=self.BG).pack(side=tk.LEFT)
        self.max_diam_var = tk.StringVar(value="999999")
        ttk.Entry(opt, textvariable=self.max_diam_var, width=8).pack(side=tk.LEFT, padx=(2, 10))
        tk.Label(opt, text="허용오차:", font=("맑은 고딕", 9), bg=self.BG).pack(side=tk.LEFT)
        self.group_tol_var = tk.StringVar(value="0.1")
        ttk.Entry(opt, textvariable=self.group_tol_var, width=6).pack(side=tk.LEFT, padx=(2, 10))

        self.opt_polyline = tk.BooleanVar(value=True)
        self.opt_arc = tk.BooleanVar(value=True)
        self.opt_bulge = tk.BooleanVar(value=True)
        self.opt_through = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Polyline", variable=self.opt_polyline).pack(side=tk.LEFT, padx=3)
        ttk.Checkbutton(opt, text="Arc", variable=self.opt_arc).pack(side=tk.LEFT, padx=3)
        ttk.Checkbutton(opt, text="Bulge", variable=self.opt_bulge).pack(side=tk.LEFT, padx=3)
        ttk.Checkbutton(opt, text="관통감지", variable=self.opt_through).pack(side=tk.LEFT, padx=3)

        self.btn_run = ttk.Button(opt, text="▶ 분석 시작", command=self._run_count)
        self.btn_run.pack(side=tk.RIGHT, padx=(10, 0))
        self.btn_export = ttk.Button(opt, text="CSV 저장", command=self._export_csv, state=tk.DISABLED)
        self.btn_export.pack(side=tk.RIGHT, padx=2)
        ttk.Button(opt, text="초기화", command=self._clear).pack(side=tk.RIGHT, padx=2)
        self.progress = ttk.Progressbar(opt, mode='indeterminate', length=100)
        self.progress.pack(side=tk.RIGHT, padx=8)

        # ===== 결과 카드 =====
        summary = tk.Frame(self.root, bg=self.BG)
        summary.pack(fill=tk.X, padx=12, pady=(0, 4))
        self.cards = {}
        for key, title, color in [("total", "총 구멍", "#1565C0"), ("circle", "Circle", "#E53935"),
                                    ("polyline", "Polyline", "#00ACC1"), ("arc", "Arc", "#FB8C00"),
                                    ("through", "관통", "#607D8B")]:
            card = tk.Frame(summary, bg="white", relief=tk.RAISED, bd=1)
            card.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2, pady=2)
            tk.Label(card, text=title, font=("맑은 고딕", 8), bg="white", fg="#888").pack(pady=(5, 0))
            lbl = tk.Label(card, text="0", font=("맑은 고딕", 20, "bold"), bg="white", fg=color)
            lbl.pack(pady=(0, 5))
            self.cards[key] = lbl

        # ===== 탭 =====
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        # 탭1: 미리보기
        preview_tab = ttk.Frame(notebook)
        notebook.add(preview_tab, text="  구멍 미리보기  ")
        self.preview = HolePreviewCanvas(preview_tab)
        self.preview.frame.pack(fill=tk.BOTH, expand=True)

        # 탭2: 상세목록
        table_tab = ttk.Frame(notebook)
        notebook.add(table_tab, text="  상세 목록  ")
        columns = ("번호", "유형", "중심X", "중심Y", "지름", "레이어", "관통")
        self.tree = ttk.Treeview(table_tab, columns=columns, show='headings', height=14)
        self.tree.tag_configure('through', background='#FFF3E0')
        col_w = {"번호": 50, "유형": 140, "중심X": 110, "중심Y": 110, "지름": 100, "레이어": 130, "관통": 60}
        for col in columns:
            self.tree.heading(col, text=col, command=lambda c=col: self._sort_tree(c))
            self.tree.column(col, width=col_w.get(col, 100), anchor=tk.CENTER)
        sb = ttk.Scrollbar(table_tab, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_table_select)

        # 탭3: 지름별 통계
        stats_tab = ttk.Frame(notebook)
        notebook.add(stats_tab, text="  지름별 통계  ")
        stats_cols = ("색상", "지름", "개수", "비율")
        self.stats_tree = ttk.Treeview(stats_tab, columns=stats_cols, show='headings', height=14)
        for col in stats_cols:
            self.stats_tree.heading(col, text=col)
            self.stats_tree.column(col, width=60 if col == "색상" else 150, anchor=tk.CENTER)
        self.stats_tree.pack(fill=tk.BOTH, expand=True)

        # 탭4: 텍스트
        text_tab = ttk.Frame(notebook)
        notebook.add(text_tab, text="  텍스트 결과  ")
        self.text_result = tk.Text(text_tab, font=("Consolas", 10), wrap=tk.WORD, state=tk.DISABLED)
        ts = ttk.Scrollbar(text_tab, orient=tk.VERTICAL, command=self.text_result.yview)
        self.text_result.configure(yscrollcommand=ts.set)
        self.text_result.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ts.pack(side=tk.RIGHT, fill=tk.Y)

        # ===== 상태바 =====
        self.status_var = tk.StringVar(value="준비됨 - DXF 파일을 선택하세요")
        tk.Label(self.root, textvariable=self.status_var,
                 font=("맑은 고딕", 9), bg="#e0e0e0", fg="#333",
                 anchor=tk.W, padx=10, pady=3).pack(fill=tk.X, side=tk.BOTTOM)

    # ── 파일 ──
    def _browse_file(self):
        path = filedialog.askopenfilename(
            title="DXF 파일 선택",
            filetypes=[
                ("DXF 파일", "*.dxf"),
                ("모든 파일", "*.*"),
            ]
        )
        if path:
            self.file_paths = [path]
            self.file_var.set(path)
            self.status_var.set(f"파일 선택: {Path(path).name}")

    def _browse_files(self):
        paths = filedialog.askopenfilenames(
            title="DXF 파일 여러 개 선택",
            filetypes=[
                ("DXF 파일", "*.dxf"),
                ("모든 파일", "*.*"),
            ]
        )
        if paths:
            self.file_paths = list(paths)
            self.file_var.set(f"{len(paths)}개 파일 선택됨")
            self.status_var.set(f"{len(paths)}개 파일 선택됨")

    # ── 분석 ──
    def _run_count(self):
        if not self.file_paths:
            messagebox.showwarning("경고", "DXF 파일을 먼저 선택하세요.")
            return
        self.btn_run.configure(state=tk.DISABLED)
        self.progress.start(10)
        self.status_var.set("분석 중...")
        threading.Thread(target=self._count_thread, daemon=True).start()

    def _count_thread(self):
        try:
            min_d = float(self.min_diam_var.get() or 0)
            max_d = float(self.max_diam_var.get() or 999999)
            group_tol = float(self.group_tol_var.get() or 0.1)
        except ValueError:
            self.root.after(0, lambda: messagebox.showerror("오류", "숫자 형식 오류"))
            self.root.after(0, self._stop_progress)
            return

        all_results = []
        for fpath in self.file_paths:
            r = count_holes(file_path=fpath, min_diameter=min_d, max_diameter=max_d,
                            detect_polyline_holes=self.opt_polyline.get(),
                            detect_arc_holes=self.opt_arc.get(),
                            detect_bulge_holes=self.opt_bulge.get(),
                            detect_through_holes=self.opt_through.get(),
                            group_tolerance=group_tol)
            all_results.append(r)

        merged = all_results[0] if len(all_results) == 1 else self._merge_results(all_results)
        self.result = merged
        dxf_path = self.file_paths[0] if len(self.file_paths) == 1 else None
        self.root.after(0, lambda: self._display_result(merged, dxf_path))

    def _merge_results(self, results):
        from collections import defaultdict
        m = HoleCountResult(file_path=f"{len(results)}개 파일")
        for r in results:
            m.holes.extend(r.holes); m.circles += r.circles
            m.closed_polylines += r.closed_polylines; m.closed_arcs += r.closed_arcs
            m.through_holes += r.through_holes; m.errors.extend(r.errors)
        m.total_holes = len(m.holes)
        dg = defaultdict(int)
        for h in m.holes:
            dg[round(round(h.diameter / 0.1) * 0.1, 3)] += 1
        m.by_diameter = dict(sorted(dg.items()))
        lg = defaultdict(int)
        for h in m.holes:
            lg[h.layer] += 1
        m.by_layer = dict(sorted(lg.items()))
        return m

    def _display_result(self, result, dxf_path=None):
        self._stop_progress()
        self.cards["total"].config(text=str(result.total_holes))
        self.cards["circle"].config(text=str(result.circles))
        self.cards["polyline"].config(text=str(result.closed_polylines))
        self.cards["arc"].config(text=str(result.closed_arcs))
        self.cards["through"].config(text=str(result.through_holes))

        self.preview.set_data(result, dxf_path)

        for item in self.tree.get_children():
            self.tree.delete(item)
        for d in get_hole_details(result):
            tags = ('through',) if d["관통"] else ()
            self.tree.insert('', tk.END, values=(
                d["번호"], d["유형"], f'{d["중심X"]:.3f}', f'{d["중심Y"]:.3f}',
                f'{d["지름"]:.3f}', d["레이어"], d["관통"]), tags=tags)

        self.text_result.configure(state=tk.NORMAL)
        self.text_result.delete('1.0', tk.END)
        self.text_result.insert('1.0', format_result(result))
        self.text_result.configure(state=tk.DISABLED)

        for item in self.stats_tree.get_children():
            self.stats_tree.delete(item)
        total = max(result.total_holes, 1)
        unique_diams = sorted(set(round(h.diameter, 2) for h in result.holes))
        diam_color_map = {d: get_color_for_index(i) for i, d in enumerate(unique_diams)}
        for diam, cnt in result.by_diameter.items():
            pct = f"{cnt / total * 100:.1f}%"
            color = diam_color_map.get(round(diam, 2), "#999")
            self.stats_tree.insert('', tk.END, values=(f"■ {color}", f"Ø{diam:.3f}", cnt, pct))

        self.btn_export.configure(state=tk.NORMAL)
        self.status_var.set(f"분석 완료: 총 {result.total_holes}개 구멍 | {len(result.by_diameter)}종 지름")
        if result.errors:
            messagebox.showwarning("경고", f"{len(result.errors)}건 경고. 텍스트 탭 확인")

    def _stop_progress(self):
        self.progress.stop()
        self.btn_run.configure(state=tk.NORMAL)

    def _sort_tree(self, col):
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children('')]
        try:
            items.sort(key=lambda t: float(t[0]))
        except ValueError:
            items.sort(key=lambda t: t[0])
        for idx, (_, k) in enumerate(items):
            self.tree.move(k, '', idx)

    def _on_table_select(self, event):
        sel = self.tree.selection()
        if not sel or not self.result:
            return
        item = self.tree.item(sel[0])
        try:
            idx = int(item['values'][0]) - 1
            if 0 <= idx < len(self.result.holes):
                hole = self.result.holes[idx]
                self.preview._redraw()
                cx, cy = self.preview._world_to_screen(hole.center[0], hole.center[1])
                r = max(hole.radius * self.preview.scale, 6)
                self.preview.canvas.create_oval(
                    cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6,
                    outline="#FFD600", fill="", width=3, dash=(5, 3))
        except (ValueError, IndexError):
            pass

    def _export_csv(self):
        if not self.result or not self.result.holes:
            messagebox.showinfo("안내", "데이터 없음")
            return
        path = filedialog.asksaveasfilename(title="CSV 저장", defaultextension=".csv",
                                             filetypes=[("CSV", "*.csv")],
                                             initialfile="hole_count_result.csv")
        if not path:
            return
        try:
            import csv
            with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                w = csv.writer(f)
                w.writerow(["번호", "유형", "중심X", "중심Y", "중심Z", "반지름", "지름", "레이어", "관통"])
                for i, h in enumerate(self.result.holes, 1):
                    w.writerow([i, h.entity_type,
                                round(h.center[0], 3), round(h.center[1], 3), round(h.center[2], 3),
                                h.radius_mm, h.diameter_mm, h.layer,
                                "O" if h.is_through_hole else ""])
                w.writerow([]); w.writerow(["=== 요약 ==="])
                w.writerow(["총 구멍", self.result.total_holes])
                w.writerow(["Circle", self.result.circles])
                w.writerow(["Polyline", self.result.closed_polylines])
                w.writerow(["Arc", self.result.closed_arcs])
                w.writerow([]); w.writerow(["=== 지름별 ==="])
                for d, c in self.result.by_diameter.items():
                    w.writerow([f"Ø{d:.3f}", c])
            messagebox.showinfo("완료", f"저장됨:\n{path}")
            self.status_var.set(f"CSV 저장: {path}")
        except Exception as e:
            messagebox.showerror("오류", f"CSV 오류: {e}")

    def _clear(self):
        self.result = None
        self.file_paths = []
        self.file_var.set("DXF 파일을 선택하세요...")
        self.status_var.set("준비됨 - DXF 파일을 선택하세요")
        for k in self.cards:
            self.cards[k].config(text="0")
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.text_result.configure(state=tk.NORMAL)
        self.text_result.delete('1.0', tk.END)
        self.text_result.configure(state=tk.DISABLED)
        for item in self.stats_tree.get_children():
            self.stats_tree.delete(item)
        self.btn_export.configure(state=tk.DISABLED)
        self.preview.holes = []
        self.preview.dxf_entities = []
        self.preview.canvas.delete("all")
        for w in self.preview.legend_frame.winfo_children():
            w.destroy()


def main():
    root = tk.Tk()
    app = CADHoleCounterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
