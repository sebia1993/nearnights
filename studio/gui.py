"""Tkinter desktop UI. Rendering is isolated from the UI thread."""
from pathlib import Path
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .core import Batch, Settings, find_blender, PALETTES, DEVICES


def open_path(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class Studio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NearNights | Stock Image Studio 0.1")
        self.geometry("1000x720")
        self.minsize(800, 600)
        self.batch = None
        self.last_settings = None
        self.folder = ""
        self.jobs = {}
        self.photo = None
        self.log_offset = 0
        self.log_job = None
        self.closing = False
        self.vars = {
            "blender": tk.StringVar(value=find_blender()),
            "output": tk.StringVar(value=str(Path.home() / "Pictures" / "NearNights")),
            "palette": tk.StringVar(value="cyan"),
            "seed": tk.StringVar(value="117"),
            "count": tk.StringVar(value="1"),
            "percent": tk.StringVar(value="25"),
            "samples": tk.StringVar(value="32"),
            "device": tk.StringVar(value="AUTO"),
            "vary_camera": tk.BooleanVar(value=True),
        }
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(150, self.poll)

    def build(self):
        from .local_ai.setup_wizard import SetupWizard
        from .local_ai.panel import LocalAIPanel
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        frame = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(frame, text="Blender")
        self.local_ai_setup = SetupWizard(self.notebook)
        self.notebook.add(self.local_ai_setup, text="Local AI 설정")
        self.local_ai_panel = LocalAIPanel(self.notebook)
        self.notebook.add(self.local_ai_panel, text="Local AI 생성")
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(5, weight=1)
        frame.rowconfigure(8, weight=0)
        ttk.Label(frame, text="NearNights  /  Stock Image Studio",
                  font=("TkDefaultFont", 18, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        for row, key, label in ((1, "blender", "Blender 실행 파일"), (2, "output", "출력 폴더")):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=self.vars[key]).grid(row=row, column=1, sticky="ew", padx=8)
            ttk.Button(frame, text="찾아보기", command=lambda k=key: self.browse(k)).grid(row=row, column=2)
        form = ttk.LabelFrame(frame, text="AI Chip V3 · 디자인 및 렌더 설정", padding=10)
        form.grid(row=3, column=0, columnspan=3, sticky="ew", pady=10)
        fields = [("palette","색상", PALETTES), ("device","렌더 장치", DEVICES),
                  ("percent","해상도 %", ("25","50","100")), ("samples","Samples", None),
                  ("seed","Seed",None), ("count","생성 수량",None)]
        for index, (key, label, options) in enumerate(fields):
            row, col = divmod(index, 3)
            ttk.Label(form, text=label).grid(row=row*2, column=col, sticky="w", padx=6)
            widget = (ttk.Combobox(form, textvariable=self.vars[key], values=options, state="readonly", width=18)
                      if options else ttk.Entry(form, textvariable=self.vars[key], width=20))
            widget.grid(row=row*2+1, column=col, sticky="ew", padx=6, pady=(2,8))
            form.columnconfigure(col, weight=1)
        ttk.Checkbutton(form, text="Seed에 따른 카메라 각도 변화", variable=self.vars["vary_camera"]).grid(row=4,column=0,columnspan=3,sticky="w")
        bar = ttk.Frame(frame)
        bar.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(0,8))
        self.start_btn = ttk.Button(bar, text="렌더링 시작", command=self.start)
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(bar, text="취소", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=6)
        self.retry_btn = ttk.Button(bar, text="실패·취소 재시도", command=self.retry_failed, state="disabled")
        self.retry_btn.pack(side="left", padx=6)
        ttk.Button(bar, text="결과 폴더", command=lambda: self.open_result(False)).pack(side="right")
        ttk.Button(bar, text="선택 이미지 열기", command=lambda: self.open_result(True)).pack(side="right", padx=6)
        pane = ttk.Panedwindow(frame, orient="horizontal")
        pane.grid(row=5, column=0, columnspan=3, sticky="nsew")
        left = ttk.Frame(pane)
        right = ttk.LabelFrame(pane, text="미리보기 (25% 결과)", padding=6)
        pane.add(left, weight=3)
        pane.add(right, weight=2)
        self.tree = ttk.Treeview(left, columns=("index","status","seed","file"), show="headings")
        for key, label, width in (("index","번호",45),("status","상태",95),("seed","Seed",80),("file","파일명",220)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, stretch=key=="file")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.preview)
        self.preview_label = ttk.Label(right, text="렌더링 후 이미지를 선택하세요.", anchor="center")
        self.preview_label.pack(fill="both", expand=True)
        self.progress = ttk.Progressbar(frame, mode="determinate")
        self.progress.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(12,4))
        self.status = ttk.Label(frame, text="대기 중 · Blender 4.2+ 필요")
        self.status.grid(row=7, column=0, columnspan=3, sticky="w")
        self.log_view = tk.Text(frame, height=5, wrap="word", state="disabled")
        self.log_view.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(8,0))

    def browse(self, key):
        if key == "blender":
            path = filedialog.askopenfilename(title="Blender 실행 파일 선택")
        else:
            path = filedialog.askdirectory(title="출력 폴더 선택")
        if path:
            self.vars[key].set(path)

    def start(self):
        if self.batch is not None:
            return
        try:
            values = {key: var.get() for key, var in self.vars.items()}
            for key in ("seed", "count", "percent", "samples"):
                values[key] = int(values[key])
            settings = Settings(**values)
            settings.validate()
        except (ValueError, OSError) as exc:
            messagebox.showerror("설정 확인", str(exc))
            return
        self.begin_batch(settings)

    def retry_failed(self):
        if self.batch or self.last_settings is None:
            return
        retry = [dict(job) for job in self.jobs.values() if job["status"] in ("failed", "cancelled")]
        if not retry:
            return
        self.begin_batch(self.last_settings, retry)

    def begin_batch(self, settings, retry=None):
        self.last_settings = settings
        self.retry_btn.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.jobs.clear()
        self.log_job = None
        self.log_offset = 0
        self.folder = ""
        self.photo = None
        self.preview_label.configure(image="", text="렌더링 후 이미지를 선택하세요.")
        self.progress.configure(maximum=settings.count if retry is None else len(retry), value=0)
        self.batch = Batch(settings, retry)
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.status.configure(text="렌더링 준비 중…")
        self.batch.start()

    def cancel(self):
        if self.batch:
            self.batch.cancel()
            self.cancel_btn.configure(state="disabled")
            self.status.configure(text="취소 요청 중…")

    def poll(self):
        import queue
        if self.batch:
            try:
                while True:
                    kind, value = self.batch.events.get_nowait()
                    if kind == "batch":
                        self.folder = value
                    elif kind == "job":
                        key = str(value["index"])
                        self.jobs[key] = value
                        if value["status"] == "running":
                            self.log_job = value["log"]
                            self.log_offset = 0
                            self.log_view.configure(state="normal")
                            self.log_view.delete("1.0", "end")
                            self.log_view.configure(state="disabled")
                        cells = (key, value["status"], value["seed"], Path(value["image"]).name)
                        if self.tree.exists(key):
                            self.tree.item(key, values=cells)
                        else:
                            self.tree.insert("", "end", iid=key, values=cells)
                        if value["status"] == "completed" and not self.tree.selection():
                            self.tree.selection_set(key)
                        if key in self.tree.selection() and value["status"] == "completed":
                            self.preview()
                        self.progress.configure(value=sum(j["status"] in ("completed","failed","cancelled") for j in self.jobs.values()))
                        self.status.configure(text=f"작업 {key}: {value['status']}")
                    elif kind == "error":
                        if not self.closing:
                            messagebox.showerror("렌더링 오류", value)
                    elif kind == "done":
                        self.read_log()
                        jobs = value["jobs"]
                        self.status.configure(text=f"종료 · 성공 {sum(j['status']=='completed' for j in jobs)} / 실패 {sum(j['status']=='failed' for j in jobs)} / 취소 {sum(j['status']=='cancelled' for j in jobs)}")
                        self.batch = None
                        self.start_btn.configure(state="normal")
                        self.cancel_btn.configure(state="disabled")
                        self.retry_btn.configure(state="normal" if any(j["status"] in ("failed", "cancelled") for j in jobs) else "disabled")
                        if self.closing:
                            self.destroy()
                            return
                        break
            except queue.Empty:
                pass
        self.read_log()
        self.after(150, self.poll)

    def read_log(self):
        if not self.log_job:
            return
        try:
            with open(self.log_job, "rb") as stream:
                stream.seek(self.log_offset)
                data = stream.read(32768)
                self.log_offset = stream.tell()
            if data:
                self.log_view.configure(state="normal")
                self.log_view.insert("end", data.decode("utf-8", errors="replace"))
                lines = int(self.log_view.index("end-1c").split(".")[0])
                if lines > 600:
                    self.log_view.delete("1.0", f"{lines-500}.0")
                self.log_view.see("end")
                self.log_view.configure(state="disabled")
        except OSError:
            pass

    def selected_job(self):
        selected = self.tree.selection()
        return self.jobs.get(selected[0]) if selected else None

    def preview(self, _event=None):
        job = self.selected_job()
        self.photo = None
        self.preview_label.configure(image="", text="완료된 25% 렌더 결과를 선택하세요.")
        if not job or job["status"] != "completed":
            return
        if job["percent"] != 25:
            self.preview_label.configure(text="고해상도 결과는 '선택 이미지 열기'로 확인하세요.")
            return
        try:
            photo = tk.PhotoImage(file=job["image"])
            factor = max(1, (photo.width()+319)//320)
            self.photo = photo.subsample(factor, factor)
            self.preview_label.configure(image=self.photo, text="")
        except tk.TclError:
            self.preview_label.configure(text="미리보기 불가 · 이미지 파일을 직접 열어주세요.")

    def open_result(self, image):
        job = self.selected_job()
        path = job["image"] if image and job and job["status"] == "completed" else self.folder if not image else ""
        if not path or not Path(path).exists():
            messagebox.showinfo("결과", "아직 열 수 있는 결과가 없습니다.")
            return
        try:
            open_path(path)
        except OSError as exc:
            messagebox.showerror("열기 실패", str(exc))

    def close(self):
        if self.closing:
            return
        if not self.local_ai_panel.can_exit():
            self.notebook.select(self.local_ai_panel)
            return
        if self.batch:
            if messagebox.askyesno("종료", "실행 중인 작업을 취소하고 종료할까요?"):
                self.closing = True
                self.local_ai_panel.exit_locked = True
                self.local_ai_panel._buttons()
                self.cancel()
        else:
            self.destroy()


def main():
    Studio().mainloop()
