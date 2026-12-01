"""History and experiment panels for the desktop interface."""
from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from src.measurement_log import (
    RESULT_FIELDS, REVIEW_LABELS, STATUS_LABELS, filter_rows, row_status,
    STAT_FIELDS, session_label, session_statistics, session_summary, write_rows,
)

ALL = "Tất cả"


class SessionViews:
    def __init__(self, app, notebook, history, experiment):
        self.app = app
        self.notebook = notebook
        self.history_page = history
        self.experiment_page = experiment
        self.filter_session = tk.StringVar(value=ALL)
        self.filter_status = tk.StringVar(value=ALL)
        self.query = tk.StringVar()
        self.image_kind = tk.StringVar(value="Có đường bao")
        self.visible_rows: list[dict] = []
        self.build_history()
        self.build_experiment()
        notebook.bind("<<NotebookTabChanged>>", self.tab_changed)

    def tab_changed(self, _event):
        if self.notebook.select() == str(self.history_page):
            self.refresh_history()
        if self.notebook.select() == str(self.experiment_page):
            self.refresh_summary()

    def build_history(self):
        page = self.history_page
        tools = ttk.Frame(page)
        tools.pack(fill="x", padx=14, pady=12)
        ttk.Label(tools, text="Phiên").pack(side="left")
        self.sessions = ttk.Combobox(tools, state="readonly", textvariable=self.filter_session, width=24)
        self.sessions.pack(side="left", padx=(6, 14))
        ttk.Label(tools, text="Mã mẫu hoặc mã vật").pack(side="left")
        ttk.Entry(tools, textvariable=self.query, width=17).pack(side="left", padx=(6, 14))
        ttk.Label(tools, text="Trạng thái").pack(side="left")
        ttk.Combobox(tools, state="readonly", textvariable=self.filter_status,
                     values=[ALL, *STATUS_LABELS.values()], width=15).pack(side="left", padx=6)
        ttk.Button(tools, text="Xuất CSV", command=self.export).pack(side="right")
        ttk.Button(tools, text="Làm mới", command=self.refresh_history).pack(side="right", padx=6)

        body = ttk.Panedwindow(page, orient="horizontal")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        results = ttk.Frame(body)
        detail = ttk.Frame(body, padding=12)
        body.add(results, weight=3)
        body.add(detail, weight=2)
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)
        cols = ("time", "object", "length", "width", "status")
        self.table = ttk.Treeview(results, columns=cols, show="headings", selectmode="browse")
        for col, title, width in zip(cols, ("Thời điểm", "Mã vật", "D (mm)", "R (mm)", "Trạng thái"),
                                     (152, 70, 80, 80, 112)):
            self.table.heading(col, text=title)
            self.table.column(col, width=width, minwidth=55, anchor="center")
        scroll = ttk.Scrollbar(results, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.count = tk.StringVar()
        ttk.Label(results, textvariable=self.count).grid(row=1, column=0, sticky="w", pady=5)

        control = ttk.Frame(detail)
        control.pack(fill="x")
        ttk.Label(control, text="Ảnh và thông tin lượt đo", font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Combobox(control, textvariable=self.image_kind, state="readonly", width=16,
                     values=("Có đường bao", "Ảnh gốc")).pack(side="right")
        self.preview = ttk.Label(detail, anchor="center")
        self.preview.pack(fill="x", pady=8)
        detail_body = ttk.Frame(detail)
        detail_body.pack(fill="both", expand=True)
        self.details = tk.Text(detail_body, height=8, wrap="word", relief="flat", state="disabled",
                               font=("Segoe UI", 10), foreground="#183353")
        self.details.pack(side="left", fill="both", expand=True)
        details_scroll = ttk.Scrollbar(detail_body, command=self.details.yview)
        details_scroll.pack(side="right", fill="y")
        self.details.configure(yscrollcommand=details_scroll.set)
        self.table.bind("<<TreeviewSelect>>", self.show_detail)
        self.image_kind.trace_add("write", self.show_detail)
        for var in (self.filter_session, self.filter_status, self.query):
            var.trace_add("write", self.apply_filters)

    def refresh_history(self):
        try:
            fields, rows = self.app.load_measurements()
        except (OSError, UnicodeError) as exc:
            messagebox.showerror("Không đọc được lịch sử", str(exc), parent=self.app.root)
            return
        self.fields = list(dict.fromkeys([*fields, *RESULT_FIELDS]))
        self.rows = rows
        labels = sorted({session_label(row) for row in rows})
        self.sessions.configure(values=[ALL, *labels])
        if self.filter_session.get() not in (ALL, *labels):
            self.filter_session.set(ALL)
        self.apply_filters()

    @staticmethod
    def size(value):
        try:
            return f"{float(value):.2f}"
        except (TypeError, ValueError):
            return "—"

    def apply_filters(self, *_):
        if not hasattr(self, "rows"):
            return
        old_selection = self.selected_row()
        session = self.filter_session.get()
        status = next((key for key, value in STATUS_LABELS.items() if value == self.filter_status.get()), "")
        self.visible_rows = list(reversed(filter_rows(self.rows, "" if session == ALL else session,
                                                      self.query.get(), status)))
        self.table.delete(*self.table.get_children())
        selected = None
        for i, row in enumerate(self.visible_rows):
            self.table.insert("", "end", iid=str(i), values=(
                (row.get("timestamp") or "—").replace("T", " ")[:19], row.get("object_code") or "—",
                self.size(row.get("length_mm")), self.size(row.get("width_mm")),
                STATUS_LABELS.get(row_status(row), "—"),
            ))
            if old_selection and row.get("sample_id") == old_selection.get("sample_id"):
                selected = str(i)
        self.count.set(f"{len(self.visible_rows)} lượt")
        if self.visible_rows:
            self.table.selection_set(selected or "0")
            self.table.see(selected or "0")
        self.show_detail()

    def selected_row(self):
        selected = self.table.selection()
        if selected and int(selected[0]) < len(self.visible_rows):
            return self.visible_rows[int(selected[0])]
        return None

    def show_detail(self, *_):
        row = self.selected_row()
        image_text = "Chưa có lượt đo phù hợp"
        photo = None
        lines = []
        if row is not None:
            key = "raw_image_file" if self.image_kind.get() == "Ảnh gốc" else "image_file"
            image_text = "Lượt này không có ảnh để xem"
            if row.get(key):
                try:
                    with Image.open(self.app.project_path / row[key]) as img:
                        img.thumbnail((410, 220), Image.Resampling.LANCZOS)
                        photo = ImageTk.PhotoImage(img.convert("RGB"), master=self.app.root)
                except (OSError, ValueError):
                    image_text = "Không mở được tệp ảnh của lượt đo"
            lines = [
                f'Mã mẫu    {row.get("sample_id") or "—"}',
                f'Phiên    {session_label(row)}',
                f'Trạng thái    {STATUS_LABELS.get(row_status(row), "—")}',
            ]
            for key, label in (
                ("reason", "Thông báo phần mềm"), ("target_review", "Kiểm tra đường bao"),
                ("operator_note", "Ghi chú của người đo"), ("object_code", "Mã vật"), ("position", "Vị trí"),
                ("angle_deg", "Góc (°)"), ("lighting", "Chiếu sáng"), ("attempt", "Lần đặt"),
                ("detector_mode", "Phương pháp"), ("model", "Mô hình"),
                ("camera_index", "Camera"), ("distance_cm", "Camera–mặt đo (cm)"),
                ("profile_name", "Hồ sơ bàn đo"), ("plane_source", "Hiệu chuẩn mặt phẳng"),
                ("intrinsic_calibrated", "Hiệu chuẩn nội tại"),
            ):
                value = row.get(key)
                if key == "detector_mode" and value:
                    value = value.removesuffix(" (khuyên dùng)")
                if value not in ("", None):
                    lines.append(f"{label}    {REVIEW_LABELS.get(value, value) if key == 'target_review' else value}")
            for keys, label, unit in (
                (("true_length_mm", "true_width_mm"), "Kích thước đối chiếu", "mm"),
                (("abs_error_length_mm", "abs_error_width_mm"), "Sai số tuyệt đối D × R", "mm"),
                (("image_width", "image_height"), "Độ phân giải", "px"),
                (("fps",), "Khung cập nhật / giây", ""), (("frame_ms",), "Xử lý khung", "ms"),
            ):
                if all(row.get(key) for key in keys):
                    values = " × ".join(str(row[key]) if unit == "px" else self.size(row[key]) for key in keys)
                    lines.append(f"{label}    {values} {unit}".rstrip())
        self.preview.configure(image=photo if photo else "", text="" if photo else image_text)
        self.preview.image = photo
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))
        self.details.configure(state="disabled")
        self.details.yview_moveto(0)

    def export(self):
        if not self.visible_rows:
            messagebox.showinfo("Chưa có dữ liệu", "Bộ lọc hiện tại không có lượt đo.", parent=self.app.root)
            return
        target = filedialog.asksaveasfilename(parent=self.app.root, title="Xuất lịch sử đang xem",
                                             defaultextension=".csv", initialfile="lich_su_do.csv",
                                             filetypes=[("Tệp CSV", "*.csv")])
        if not target:
            return
        path = Path(target)
        if path.resolve() == self.app.measurements_path.resolve():
            messagebox.showwarning("Chọn tệp khác", "Hãy chọn tên khác để giữ toàn bộ lịch sử đo.",
                                   parent=self.app.root)
            return
        try:
            write_rows(path, self.fields, self.visible_rows)
        except OSError as exc:
            messagebox.showerror("Không xuất được CSV", str(exc), parent=self.app.root)
            return
        self.app.status_var.set(f"Đã xuất {len(self.visible_rows)} lượt vào {path.name}")

    def build_experiment(self):
        page = self.experiment_page
        page.columnconfigure(0, weight=1)
        page.columnconfigure(1, weight=1)
        session = ttk.LabelFrame(page, text="Phiên thu thập", padding=14)
        metadata = ttk.LabelFrame(page, text="Thông tin lượt thử", padding=14)
        session.grid(row=0, column=0, sticky="new", padx=(14, 7), pady=14)
        metadata.grid(row=0, column=1, sticky="new", padx=(7, 14), pady=14)
        for frame in (session, metadata):
            frame.columnconfigure(1, weight=1)

        self.session_name = tk.StringVar()
        ttk.Label(session, text="Tên phiên").grid(row=0, column=0, sticky="w")
        self.session_entry = ttk.Entry(session, textvariable=self.session_name)
        self.session_entry.grid(row=0, column=1, sticky="ew", padx=8)
        self.start_button = ttk.Button(session, text="Bắt đầu phiên", style="Primary.TButton", command=self.start_session)
        self.start_button.grid(row=1, column=0, sticky="w", pady=9)
        self.end_button = ttk.Button(session, text="Kết thúc phiên", command=self.end_session, state="disabled")
        self.end_button.grid(row=1, column=1, sticky="w", padx=8, pady=9)
        self.summary = tk.StringVar()
        ttk.Label(session, textvariable=self.summary, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.inputs = {}
        for index, (key, label, default) in enumerate((
            ("object_code", "Mã vật", ""), ("position", "Vị trí", ""), ("angle_deg", "Góc danh định (°)", ""),
            ("lighting", "Điều kiện chiếu sáng", ""), ("attempt", "Lần đặt lại", "1"),
            ("reference_length", "Chiều dài đối chiếu (mm)", ""),
            ("reference_width", "Chiều rộng đối chiếu (mm)", ""), ("operator_note", "Ghi chú của người đo", ""),
        )):
            self.inputs[key] = var = tk.StringVar(value=default)
            ttk.Label(metadata, text=label).grid(row=index, column=0, sticky="w", pady=4)
            ttk.Entry(metadata, textvariable=var).grid(row=index, column=1, sticky="ew", padx=(12, 0), pady=4)
        self.review = tk.StringVar(value=REVIEW_LABELS[""])
        ttk.Label(metadata, text="Kiểm tra đường bao").grid(row=8, column=0, sticky="w", pady=4)
        ttk.Combobox(metadata, textvariable=self.review, state="readonly",
                     values=list(REVIEW_LABELS.values())).grid(row=8, column=1, sticky="ew", padx=(12, 0))
        ttk.Label(metadata, text="Thông tin trên áp dụng cho lượt tiếp theo.", foreground="#52657b").grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(9, 0))
        self.history_button = ttk.Button(session, text="Xem các lượt của phiên", command=self.show_session)
        self.history_button.grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Button(session, text="Bảng thống kê và xuất CSV", command=self.show_statistics).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.refresh_summary()

    def show_session(self):
        session_id = self.app.active_session_id or self.app.last_session_id
        try:
            _, rows = self.app.load_measurements()
        except (OSError, UnicodeError) as exc:
            messagebox.showerror("Không đọc được lịch sử", str(exc), parent=self.app.root)
            return
        row = next((row for row in rows if row.get("session_id") == session_id), None)
        if row is None:
            messagebox.showinfo("Chưa có lượt thử", "Ghi ít nhất một lượt trước khi mở lịch sử phiên.",
                                parent=self.app.root)
            return
        self.query.set("")
        self.filter_status.set(ALL)
        self.notebook.select(self.history_page)
        self.refresh_history()
        self.filter_session.set(session_label(row))

    def show_statistics(self):
        session_id = self.app.active_session_id or self.app.last_session_id
        try:
            _, rows = self.app.load_measurements()
        except (OSError, UnicodeError) as exc:
            messagebox.showerror("Không đọc được lịch sử", str(exc), parent=self.app.root)
            return
        if not session_id:
            session_id = next((row.get("session_id") for row in reversed(rows) if row.get("session_id")), "")
        summaries = session_statistics(rows, session_id)
        if not summaries:
            messagebox.showinfo("Chưa có lượt thử", "Ghi một lượt trong phiên để xem thống kê.",
                                parent=self.app.root)
            return
        dialog = tk.Toplevel(self.app.root)
        dialog.title("Thống kê phiên thử nghiệm")
        dialog.transient(self.app.root)
        dialog.geometry("920x390")
        info = next(row for row in rows if row.get("session_id") == session_id)
        ttk.Label(dialog, text=session_label(info), padding=10, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        frame = ttk.Frame(dialog, padding=(10, 0))
        frame.pack(fill="both", expand=True)
        columns = (
            ("object", "Mã vật", 85), ("mode", "Nhánh đo", 140), ("returned", "Trả số / lượt", 95),
            ("wrong", "Nhầm vùng", 85), ("n", "Có đối chiếu", 90),
            ("bias", "Bias D / R", 105), ("mae", "MAE D / R", 105), ("rmse", "RMSE D / R", 105),
        )
        table = ttk.Treeview(frame, show="headings", columns=[item[0] for item in columns])
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        for key, title, width in columns:
            table.heading(key, text=title)
            table.column(key, width=width, anchor="center")
        for row in summaries:
            errors = []
            for metric in ("bias", "mae", "rmse"):
                errors.append(f"{row[f'{metric}_l_mm']:.2f} / {row[f'{metric}_w_mm']:.2f}"
                              if row["n_errors"] else "—")
            table.insert("", "end", values=(row["object_code"] or "—", row["detector_mode"] or "—",
                         f"{row['returned']} / {row['total']}", row["wrong_target"], row["n_errors"], *errors))
        ttk.Label(dialog, text="Sai số tính bằng mm trên lượt trả số có đối chiếu, kể cả lượt chọn nhầm vùng.",
                  padding=10, wraplength=850).pack(anchor="w")

        def export_stats():
            output = filedialog.asksaveasfilename(parent=dialog, defaultextension=".csv",
                                                  filetypes=[("CSV", "*.csv")],
                                                  initialfile="thong_ke_phien.csv")
            if output:
                try:
                    write_rows(Path(output), list(STAT_FIELDS), summaries)
                except OSError as exc:
                    messagebox.showerror("Không xuất được thống kê", str(exc), parent=dialog)

        ttk.Button(dialog, text="Xuất bảng CSV", command=export_stats,
                   style="Primary.TButton").pack(anchor="e", padx=10, pady=(0, 10))

    def start_session(self):
        if self.app.start_session(self.session_name.get()):
            self.session_entry.configure(state="readonly")
            self.start_button.state(["disabled"])
            self.end_button.state(["!disabled"])
            self.refresh_summary()
            self.notebook.select(0)

    def end_session(self):
        self.app.end_session()
        self.session_entry.configure(state="normal")
        self.start_button.state(["!disabled"])
        self.end_button.state(["disabled"])

    def refresh_summary(self):
        session_id = self.app.active_session_id or self.app.last_session_id
        if not session_id:
            self.summary.set("Chưa mở phiên thử nghiệm.")
            return
        try:
            _, rows = self.app.load_measurements()
        except (OSError, UnicodeError) as exc:
            self.summary.set(f"Không đọc được dữ liệu phiên. {exc}")
            return
        counts = session_summary(rows, session_id)
        state = "Đang thu thập" if self.app.active_session_id else "Đã kết thúc"
        self.summary.set(f"{state} · {counts['total']} lượt\n\n"
                         f"Trả số đo                       {counts['accepted']}\n"
                         f"Từ chối                           {counts['rejected']}\n"
                         f"Chưa ổn định                  {counts['pending']}\n"
                         f"Xác nhận nhầm vùng      {counts['wrong']}")

    def next_trial(self):
        values = {key: var.get().strip() for key, var in self.inputs.items()}
        values["target_review"] = next((key for key, label in REVIEW_LABELS.items()
                                        if label == self.review.get()), "")
        return values

    def trial_saved(self, values):
        self.inputs["operator_note"].set("")
        self.review.set(REVIEW_LABELS[""])
        if values["attempt"]:
            self.inputs["attempt"].set(str(int(values["attempt"]) + 1))
