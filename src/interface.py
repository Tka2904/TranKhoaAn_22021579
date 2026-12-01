"""Presentation layer for the planar measurement application."""
from pathlib import Path
import math
import os
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from zipfile import BadZipFile
from PIL import Image, ImageTk

from src.bench_profiles import list_profiles
from src.measurement_log import REVIEW_LABELS
from src.session_views import SessionViews

NAVY = '#183353'
TEAL = '#108b91'
BG = '#f3f6fa'
WHITE = '#ffffff'
MUTED = '#52657b'


def build_interface(app):
    root = app.root
    root.title('TranKhoaAn_22021579')
    width = min(1440, root.winfo_screenwidth() - 32)
    height = min(920, root.winfo_screenheight() - 88)
    root.geometry(f'{width}x{height}+8+8')
    root.minsize(min(1040, width), min(650, height))
    root.configure(bg=BG)
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=('Segoe UI', 10), foreground=NAVY)
    style.configure('TFrame', background=WHITE)
    style.configure('TLabel', background=WHITE, foreground=NAVY)
    style.configure('TButton', padding=(8, 4), background='#e8eef4', borderwidth=0)
    style.map('TButton', background=[('active', '#d9e4ed')])
    style.configure('Primary.TButton', background=TEAL, foreground=WHITE)
    style.map('Primary.TButton', background=[('active', '#07777d')])
    style.configure('TLabelframe', background=WHITE, bordercolor='#d7e0e9', relief='solid')
    style.configure('TLabelframe.Label', background=WHITE, font=('Segoe UI', 12, 'bold'))
    style.configure('TEntry', padding=5)
    style.configure('TCombobox', padding=5)
    style.configure('TNotebook', background=BG, borderwidth=0)
    style.configure('TNotebook.Tab', background='#e8eef4', padding=(14, 6))
    style.map('TNotebook.Tab', background=[('selected', WHITE)], foreground=[('selected', TEAL)])
    style.configure('Treeview', rowheight=28, background=WHITE, fieldbackground=WHITE)
    style.configure('Treeview.Heading', padding=(5, 4), background='#e8eef4')
    style.map('Treeview', background=[('selected', '#d8eeef')], foreground=[('selected', NAVY)])

    header = tk.Frame(root, bg=WHITE, padx=18, pady=6)
    header.pack(fill='x', padx=12, pady=(10, 7))
    logo_path = Path(__file__).resolve().parents[1] / 'assets/uet_logo.png'
    if logo_path.exists():
        logo = Image.open(logo_path).convert('RGBA')
        logo.thumbnail((235, 62), Image.Resampling.LANCZOS)
        app.logo_photo = ImageTk.PhotoImage(logo)
        tk.Label(header, image=app.logo_photo, bg=WHITE).pack(side='left', padx=(0, 22))
    identity = tk.Frame(header, bg=WHITE)
    identity.pack(side='left', fill='x', expand=True)
    title = tk.Label(identity, text='Ước lượng kích thước vật thể bằng thị giác máy', font=('Segoe UI', 16, 'bold'), fg=NAVY, bg=WHITE, anchor='w', justify='left', wraplength=1030)
    title.pack(anchor='w', fill='x')
    identity.bind('<Configure>', lambda e: title.configure(wraplength=max(500, e.width-10)))
    tk.Label(identity, text='Trần Khoa An   •   MSV: 22021579   •   Lớp: K67-M-AT', font=('Segoe UI', 11), bg=WHITE, fg=NAVY).pack(anchor='w', pady=(3, 0))
    tk.Label(identity, text='Giảng viên hướng dẫn: Đinh Trần Hiệp', font=('Segoe UI', 10), bg=WHITE, fg=MUTED).pack(anchor='w')

    notebook = ttk.Notebook(root)
    notebook.pack(fill='both', expand=True, padx=12)
    main = tk.Frame(notebook, bg=BG)
    history = ttk.Frame(notebook)
    experiment = ttk.Frame(notebook)
    notebook.add(main, text="Đo trực tiếp")
    notebook.add(history, text="Lịch sử")
    notebook.add(experiment, text="Phiên thử nghiệm")
    app.session_views = SessionViews(app, notebook, history, experiment)
    main.columnconfigure(0, weight=1)
    main.columnconfigure(1, weight=0, minsize=405)
    main.rowconfigure(0, weight=1)
    left = tk.Frame(main, bg=BG)
    left.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
    left.rowconfigure(0, weight=1)
    left.columnconfigure(0, weight=1)
    view = tk.Frame(left, bg=WHITE, highlightthickness=1, highlightbackground='#d7e0e9')
    view.grid(row=0, column=0, sticky='nsew')
    view.rowconfigure(1, weight=1)
    view.columnconfigure(0, weight=1)
    top = tk.Frame(view, bg=WHITE)
    top.grid(row=0, column=0, sticky='ew', padx=10, pady=9)
    tk.Label(top, text='Hình ảnh camera', bg=WHITE, fg=NAVY, font=('Segoe UI', 12, 'bold')).pack(side='left')
    app.camera_state_var = tk.StringVar(value='Chưa kết nối')
    tk.Label(top, textvariable=app.camera_state_var, bg=WHITE, fg=TEAL).pack(side='right')
    tk.Label(top, textvariable=app.fps_display, bg=WHITE, fg=MUTED).pack(side='right', padx=14)
    video_area = tk.Frame(view, bg='#e7edf3', width=760, height=440)
    video_area.grid(row=1, column=0, sticky='nsew', padx=9, pady=(0, 9))
    video_area.grid_propagate(False)
    video_area.rowconfigure(0, weight=1)
    video_area.columnconfigure(0, weight=1)
    app.video_label = tk.Label(video_area, text='CAMERA CHƯA KHỞI ĐỘNG\n\nBấm Bắt đầu để mở hình ảnh', bg='#e7edf3', fg=MUTED, anchor='center', font=('Segoe UI', 13))
    app.video_label.grid(row=0, column=0, sticky='nsew')
    app.video_label.bind('<Button-1>', app._on_video_click)
    app.video_label.bind('<Button-3>', app.clear_target_point)
    toolbar = tk.Frame(view, bg=WHITE)
    toolbar.grid(row=2, column=0, sticky='ew', padx=10, pady=(0, 6))
    tk.Label(toolbar, text='Nhấp vào hộp để chọn vùng đo', bg=WHITE, fg=MUTED).pack(side='left')
    ttk.Button(toolbar, text='Đo ở tâm ảnh', command=app.clear_target_point).pack(side='right')
    tk.Label(toolbar, textvariable=app.target_display, bg=WHITE, fg=MUTED).pack(side='right', padx=8)

    result = tk.Frame(left, bg=WHITE, padx=14, pady=10, highlightthickness=1, highlightbackground='#d7e0e9')
    result.grid(row=1, column=0, sticky='ew', pady=(10, 0))
    result_top = tk.Frame(result, bg=WHITE)
    result_top.pack(fill='x')
    tk.Label(result_top, text='KẾT QUẢ ĐO', bg=WHITE, fg=NAVY,
             font=('Segoe UI', 11, 'bold')).pack(side='left')
    app.capture_button = ttk.Button(result_top, text='Lưu kết quả', command=app.save_sample,
                                    style='Primary.TButton')
    app.capture_button.pack(side='right')
    tk.Label(result_top, text='F8', bg=WHITE, fg=MUTED).pack(side='right', padx=7)
    nums = tk.Frame(result, bg=WHITE)
    nums.pack(fill='x', pady=(7, 3))
    app.length_display = tk.StringVar(value='— mm')
    app.width_display = tk.StringVar(value='— mm')
    app.quality_display = tk.StringVar(value='Ổn định: —\nHình học: —')
    for label, var in [('Chiều dài', app.length_display), ('Chiều rộng', app.width_display)]:
        col = tk.Frame(nums, bg=WHITE)
        col.pack(side='left', expand=True, fill='x')
        tk.Label(col, text=label, bg=WHITE, fg=MUTED).pack(anchor='w')
        tk.Label(col, textvariable=var, bg=WHITE, fg=TEAL, font=('Segoe UI', 24, 'bold')).pack(anchor='w')
    tk.Label(nums, textvariable=app.quality_display, bg=WHITE, fg=NAVY, justify='left').pack(side='right', padx=8)
    app.result_detail_display = tk.StringVar(value=app.result_var.get())
    app.comparison_display = tk.StringVar()
    tk.Label(result, textvariable=app.result_detail_display, bg=WHITE, fg='#9a4c16',
             wraplength=620, justify='left', anchor='w').pack(fill='x')
    tk.Label(result, textvariable=app.comparison_display, bg=WHITE, fg=NAVY,
             wraplength=620, justify='left', anchor='w').pack(fill='x')
    tk.Label(result, textvariable=app.region_display, bg=WHITE, fg='#9a4c16',
             wraplength=620, justify='left', anchor='w').pack(fill='x')

    side = ttk.Frame(main, width=405)
    side.grid(row=0, column=1, sticky='nsew')
    side.grid_propagate(False)
    scroller = tk.Canvas(side, width=405, highlightthickness=0, bg=WHITE)
    scroll = ttk.Scrollbar(side, orient='vertical', command=scroller.yview)
    scroller.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    scroller.pack(side='left', fill='both', expand=True)
    right = ttk.Frame(scroller)
    window = scroller.create_window((0,0), window=right, anchor='nw')
    scroller.bind('<Configure>', lambda e: scroller.itemconfigure(window, width=e.width))
    right.bind('<Configure>', lambda e: scroller.configure(scrollregion=scroller.bbox('all')))
    def wheel(event):
        if right.winfo_reqheight() > scroller.winfo_height():
            scroller.yview_scroll(int(-event.delta/120), 'units')
    def bind_wheel(widget):
        widget.bind('<MouseWheel>', wheel, add='+')
        for child in widget.winfo_children(): bind_wheel(child)
    right.columnconfigure(0, weight=1)
    def group(name):
        f = ttk.LabelFrame(right, text=name, padding=8)
        f.pack(fill='x', pady=(0, 9))
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        return f
    def row(parent, label, var, r):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky='w', pady=2)
        ttk.Entry(parent, textvariable=var, width=10).grid(row=r, column=1, sticky='ew', padx=(8,0), pady=2)
    def pair(parent, a, b, r):
        f=ttk.Frame(parent);f.grid(row=r,column=0,columnspan=2,sticky='ew',pady=4)
        ttk.Entry(f,textvariable=a,width=10).pack(side='left',expand=True,fill='x')
        ttk.Label(f,text=' × ').pack(side='left')
        ttk.Entry(f,textvariable=b,width=10).pack(side='left',expand=True,fill='x')
    def buttons(parent, items, r):
        f=ttk.Frame(parent);f.grid(row=r,column=0,columnspan=2,sticky='ew',pady=(5,2))
        for i,(name,cmd,primary) in enumerate(items):
            ttk.Button(f,text=name,command=cmd,style='Primary.TButton' if primary else 'TButton').pack(side='left',expand=True,fill='x',padx=(0,5 if i<len(items)-1 else 0))
    f=group('Camera và nhận dạng')
    ttk.Label(f,text='Camera').grid(row=0,column=0,sticky='w')
    app.camera_select = ttk.Spinbox(f, from_=0, to=10, textvariable=app.camera_var, width=8)
    app.camera_select.grid(row=0, column=1, sticky='ew', padx=(8, 0))
    ttk.Label(f, text='Độ phân giải').grid(row=1, column=0, sticky='w', pady=(6, 2))
    app.resolution_select = ttk.Combobox(f, textvariable=app.resolution_var, state='readonly',
                                        values=app.resolution_options, width=16)
    app.resolution_select.grid(row=1, column=1, sticky='ew', padx=(8, 0), pady=(6, 2))
    ttk.Label(f,text='Chế độ nhận dạng').grid(row=2,column=0,columnspan=2,sticky='w',pady=(6,2))
    ttk.Combobox(f,textvariable=app.detector_var,state='readonly',values=('Nền trống','Contour (nhanh)','YOLO11-seg','Kết hợp')).grid(row=3,column=0,columnspan=2,sticky='ew')
    row(f,'Ngưỡng tin cậy',app.conf_var,4)
    buttons(f,[('Bắt đầu',app.start,True),('Dừng',app.stop,False)],5)
    app.detector_note_var = tk.StringVar()
    def update_detector_note(*_):
        mode = app.detector_var.get()
        if mode == 'YOLO11-seg':
            note = 'Mô hình phân vùng mặt hộp đã huấn luyện'
        elif mode == 'Kết hợp':
            note = 'Nền trống, đường biên và mô hình đã huấn luyện'
        elif mode == 'Contour (nhanh)':
            note = 'Đang dùng phương pháp đường biên'
        else:
            note = 'Đang dùng phương pháp nền trống'
        app.detector_note_var.set(note)
    app.detector_var.trace_add('write', update_detector_note)
    update_detector_note()
    ttk.Label(f,textvariable=app.detector_note_var,foreground=TEAL,wraplength=350).grid(row=6,column=0,columnspan=2,sticky='w',pady=(5,2))
    f=group('Hiệu chuẩn mặt phẳng')
    ttk.Label(f,textvariable=app.calibration_var,foreground=TEAL,wraplength=350).grid(
        row=0,column=0,columnspan=2,sticky='w',pady=(0,4))
    buttons(f,[('Hiệu chuẩn bằng bàn cờ…', lambda: open_grid_dialog(app), True)],1)
    ttk.Checkbutton(f, text='Hiện vùng đã phủ bằng bàn cờ', variable=app.grid_overlay_var).grid(
        row=2, column=0, columnspan=2, sticky='w', pady=(2, 4))
    ttk.Label(f,text='Mẫu chữ nhật R × C (mm)').grid(row=3,column=0,columnspan=2,sticky='w')
    pair(f,app.reference_width_var,app.reference_height_var,4)
    buttons(f,[('Chọn 4 góc',app.begin_manual_calibration,False),('Xóa hiệu chuẩn',app.clear_plane,False)],5)
    row(f,'Cạnh ArUco (mm)',app.marker_size_var,6)
    buttons(f,[('Khóa theo ArUco',app.lock_aruco_plane,False)],7)
    row(f,'Camera–mặt phẳng (cm)',app.distance_cm_var,8)
    buttons(f,[('Ghi nền trống',app.capture_empty_background,False)],9)
    f=group('Đối chiếu và lưu kết quả')
    ttk.Label(f, textvariable=app.session_display, foreground=TEAL, wraplength=350).grid(
        row=0, column=0, columnspan=2, sticky='w', pady=(0, 3))
    ttk.Label(f, text='Đối chiếu khi đo thường D × R (mm)').grid(row=1, column=0, columnspan=2, sticky='w')
    pair(f, app.true_length_var, app.true_width_var, 2)
    ttk.Label(f, text='Để 0 × 0 khi chưa biết kích thước.', foreground=MUTED).grid(
        row=3, column=0, columnspan=2, sticky='w')
    ttk.Label(f, text='Kiểm tra đường bao (khi thử nghiệm)', foreground=MUTED).grid(
        row=4, column=0, columnspan=2, sticky='w', pady=(6, 2))
    ttk.Combobox(f, textvariable=app.session_views.review, state='readonly',
                 values=list(REVIEW_LABELS.values())).grid(row=5, column=0, columnspan=2, sticky='ew')
    row(f, 'Dung sai mỗi cạnh (mm)', app.tolerance_var, 6)
    ttk.Button(f, text='Thông tin phiên thử nghiệm', command=lambda: notebook.select(experiment)).grid(
        row=7, column=0, columnspan=2, sticky='ew', pady=(4, 0))
    build_profiles(app, group('Hồ sơ bàn đo'), buttons)
    footer=tk.Frame(root,bg=WHITE,padx=12,pady=5)
    footer.pack(side='bottom',fill='x',pady=(8,0),before=notebook)
    tk.Label(footer,textvariable=app.status_var,bg=WHITE,fg=MUTED,anchor='w',wraplength=970).pack(side='left',fill='x',expand=True)
    ttk.Button(footer,text='Mở thư mục ảnh',command=lambda: open_images(app)).pack(side='right')
    ttk.Button(footer, text='Lịch sử', command=lambda: notebook.select(history)).pack(side='right', padx=6)
    def capture_key(_event):
        if notebook.select() == str(main):
            app.save_sample()
    root.bind('<F8>', capture_key)
    root.bind('<Escape>', lambda _: app.cancel_manual_calibration() if notebook.select() == str(main) else None)
    for variable in (app.result_var, app.true_length_var, app.true_width_var, app.tolerance_var,
                     *app.session_views.inputs.values(), app.session_display):
        variable.trace_add('write', lambda *_: refresh_result(app))
    refresh_result(app)
    bind_wheel(right)


def build_profiles(app, panel, buttons):
    ttk.Label(panel, textvariable=app.profile_display, foreground=TEAL, wraplength=345).grid(
        row=0, column=0, columnspan=2, sticky='w')
    chosen = tk.StringVar()
    selector = ttk.Combobox(panel, state='readonly', textvariable=chosen, width=20)
    selector.grid(row=1, column=0, columnspan=2, sticky='ew', pady=4)

    def refresh_profiles():
        selector.configure(values=list(list_profiles(app.profiles_path)))

    def save():
        name = simpledialog.askstring('Lưu hồ sơ bàn đo', 'Tên hồ sơ', parent=app.root)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in list_profiles(app.profiles_path) and not messagebox.askyesno(
            'Cập nhật hồ sơ', f'Ghi đè cài đặt của hồ sơ “{name}”?', parent=app.root,
        ):
            return
        try:
            app.save_bench_profile(name)
        except (OSError, ValueError) as exc:
            messagebox.showwarning('Không lưu được hồ sơ', str(exc), parent=app.root)
            return
        refresh_profiles()
        chosen.set(name)

    def apply():
        if not chosen.get():
            messagebox.showinfo('Chọn hồ sơ', 'Chọn một hồ sơ trong danh sách.', parent=app.root)
            return
        try:
            app.apply_bench_profile(chosen.get())
        except (OSError, ValueError, KeyError, BadZipFile) as exc:
            messagebox.showerror('Không mở được hồ sơ', str(exc), parent=app.root)

    def moved():
        if messagebox.askyesno('Camera đã di chuyển',
                               'Hiệu chuẩn và ảnh nền hiện tại cần được ghi lại. Tiếp tục?',
                               parent=app.root):
            app.camera_moved()

    buttons(panel, [('Áp dụng', apply, True), ('Lưu hồ sơ', save, False)], 2)
    buttons(panel, [('Camera đã di chuyển', moved, False)], 3)
    refresh_profiles()


class GridDialog(simpledialog.Dialog):
    def body(self, main):
        ttk.Label(main, text="Đặt bàn cờ phẳng, cùng cao độ với mặt cần đo.",
                  wraplength=360).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(main, text="Đếm các giao điểm bên trong bàn cờ và đo cạnh ô đã in.",
                  wraplength=360).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.entries = []
        for row, (label, default) in enumerate(
                (("Góc trong theo chiều ngang", "6"), ("Góc trong theo chiều dọc", "6"),
                 ("Cạnh ô (mm)", "25")), 2):
            ttk.Label(main, text=label).grid(row=row, column=0, sticky="w")
            entry = ttk.Entry(main, width=10)
            entry.insert(0, default)
            entry.grid(row=row, column=1, padx=(8, 0), pady=3)
            self.entries.append(entry)
        return self.entries[0]

    def validate(self):
        try:
            columns, rows = (int(entry.get()) for entry in self.entries[:2])
            square = float(self.entries[2].get().replace(",", "."))
            if not (3 <= columns <= 20 and 3 <= rows <= 20 and math.isfinite(square) and square > 0):
                raise ValueError
        except ValueError:
            messagebox.showwarning("Thông số bàn cờ", "Nhập 3–20 góc trong mỗi chiều và cạnh ô dương.",
                                   parent=self)
            return False
        self.result = columns, rows, square
        return True

    def buttonbox(self):
        box = ttk.Frame(self, padding=8)
        ttk.Button(box, text="Tính hiệu chuẩn", command=self.ok, style="Primary.TButton").pack(side="left", padx=4)
        ttk.Button(box, text="Hủy", command=self.cancel).pack(side="left", padx=4)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        box.pack()


def open_grid_dialog(app):
    if not app.running or app.last_frame is None:
        messagebox.showinfo("Hiệu chuẩn bàn cờ", "Mở camera và đặt bàn cờ trong ảnh.", parent=app.root)
        return
    dialog = GridDialog(app.root, title="Hiệu chuẩn mặt phẳng bằng bàn cờ")
    if dialog.result is not None:
        app.begin_grid_calibration(*dialog.result)


def refresh_result(app):
    result = app.last_result
    app.result_detail_display.set("" if result else app.result_var.get())
    app.region_display.set("Khung đo vượt vùng đã phủ bằng bàn cờ" if app.frame_region is False else "")
    app.comparison_display.set("")
    if result is None:
        app.length_display.set('— mm')
        app.width_display.set('— mm')
        app.quality_display.set('Ổn định: —\\nHình học: —')
        return
    app.length_display.set(f"{result['length_mm']:.1f} mm")
    app.width_display.set(f"{result['width_mm']:.1f} mm")
    app.quality_display.set(f"Ổn định: {max(0., 1.-result['stability_cv']):.1%}\\n"
                            f"Hình học: {result['rectangularity']:.0%}")
    try:
        trial = app.session_views.next_trial() if app.active_session_id else None
        reference = app._reference_sizes(trial)
        tolerance = app._tolerance_mm()
        if reference is None or tolerance is None:
            return
    except (ValueError, tk.TclError):
        return
    delta_l = result["length_mm"] - reference[0]
    delta_w = result["width_mm"] - reference[1]
    verdict = "Trong dung sai" if max(abs(delta_l), abs(delta_w)) <= tolerance else "Vượt dung sai"
    app.comparison_display.set(f"{verdict} · Δ dài {delta_l:+.2f} mm · Δ rộng {delta_w:+.2f} mm")


def open_images(app):
    folder=Path(__file__).resolve().parents[1]/'measurement_images'
    folder.mkdir(exist_ok=True)
    os.startfile(str(folder))
