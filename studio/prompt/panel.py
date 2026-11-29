"""Validated prompt form and Tk panel; no bpy or executable prompt content."""
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, messagebox
from .parser import parse_prompt
from .schema import SceneSpec
from .validator import ENUMS, OBJECTS, RATIOS
from ..core import Settings, DEVICES


def analysis_to_settings(result, blender, output, device, prompt_text=""):
    if not result.ready:
        raise ValueError("먼저 지원되는 프롬프트를 분석하세요.")
    spec = SceneSpec.from_dict(result.spec.to_dict())
    settings = Settings(blender, output, seed=spec.seed, count=spec.count,
                        percent=spec.percent, samples=spec.samples, device=device,
                        vary_camera=spec.vary, scene_spec=spec.to_dict(),
                        prompt_text=prompt_text)
    settings.validate()
    return settings


def select_retry_jobs(jobs, selected=()):
    keys = tuple(selected) or tuple(jobs)
    return [jobs[k] for k in dict.fromkeys(keys)
            if k in jobs and jobs[k].get("status") in ("failed", "cancelled")]


class PromptController:
    def __init__(self):
        self.prompt = ""
        self.result = None
        self.confirmed = False
        self.edit_error = ""

    def set_prompt(self, prompt):
        self.prompt = prompt
        self.result = None
        self.confirmed = False
        self.edit_error = ""

    def analyze(self):
        self.confirmed = False
        self.edit_error = ""
        self.result = parse_prompt(self.prompt)
        return self.result

    def edit(self, changes):
        self.confirmed = False
        self.edit_error = ""
        try:
            if self.result is None or not self.result.ready:
                raise ValueError("먼저 유효한 프롬프트를 분석하세요.")
            data = self.result.spec.to_dict()
            if type(changes) is not dict or not set(changes) <= set(data) - {"schema_version", "locked_fields"}:
                raise ValueError("Unsupported scene edit")
            data.update(changes)
            data["locked_fields"] = sorted(set(data["locked_fields"]) | set(changes))
            spec = SceneSpec.from_dict(data)
            self.result = replace(self.result, spec=spec,
                                  defaults=[k for k in self.result.defaults if k not in changes],
                                  recognized=sorted(set(self.result.recognized) | {f"Edited: {k}" for k in changes}))
        except (TypeError, ValueError) as exc:
            self.edit_error = str(exc)
            raise ValueError(self.edit_error) from exc
        return self.result

    def confirm(self):
        if self.result is None or not self.result.ready or self.edit_error:
            raise ValueError(self.edit_error or "유효한 분석 결과가 필요합니다.")
        SceneSpec.from_dict(self.result.spec.to_dict())
        self.confirmed = True

    @property
    def can_generate(self):
        return bool(self.confirmed and self.result and self.result.ready and not self.edit_error)

    def build_settings(self, blender, output, device):
        if not self.can_generate:
            raise ValueError("분석 결과를 확인한 후 생성하세요.")
        return analysis_to_settings(self.result, blender, output, device, self.prompt)


LABELS = {
    "template": "카테고리", "object_kind": "사물", "object_count": "사물 개수",
    "object_scale": "크기", "rotation_deg": "회전", "background_color": "배경 색상",
    "background_style": "배경 종류", "object_color": "사물 색상", "emission_color": "발광 색상",
    "material": "재질", "lighting": "조명", "camera": "카메라", "subject_position": "피사체 위치",
    "copy_space": "광고 여백", "style": "스타일", "width": "가로 px", "height": "세로 px",
    "percent": "품질 %", "samples": "Samples", "count": "생성 수량", "seed": "Seed",
    "vary": "변형 사용", "image_format": "파일 형식", "save_blend": ".blend 저장",
}


class PromptPanel(ttk.Frame):
    def __init__(self, parent, on_generate, on_change=lambda: None, device_var=None):
        super().__init__(parent, padding=8)
        self.controller = PromptController()
        self.on_generate = on_generate
        self.on_change = on_change
        self.busy = False
        self.columnconfigure(0, weight=1)
        ttk.Label(self, text="한/영 프롬프트 · 예: AI chip, blue neon, 4 images").grid(row=0, column=0, sticky="w")
        self.prompt_input = tk.Text(self, height=2, wrap="word")
        self.prompt_input.grid(row=1, column=0, sticky="ew", pady=3)
        self.prompt_input.bind("<<Modified>>", self._changed)
        buttons = ttk.Frame(self)
        buttons.grid(row=2, column=0, sticky="ew")
        self.analyze_btn = ttk.Button(buttons, text="분석", command=self.analyze)
        self.analyze_btn.pack(side="left")
        self.edit_btn = ttk.Button(buttons, text="장면 설정 편집", command=self.edit_dialog, state="disabled")
        self.edit_btn.pack(side="left", padx=4)
        self.confirm_btn = ttk.Button(buttons, text="분석 결과 확인", command=self.confirm, state="disabled")
        self.confirm_btn.pack(side="left", padx=4)
        if device_var is not None:
            ttk.Combobox(buttons, textvariable=device_var, values=DEVICES,
                         state="readonly", width=9).pack(side="right")
            ttk.Label(buttons, text="렌더 장치").pack(side="right", padx=4)
        details = ttk.Frame(self)
        details.grid(row=3, column=0, sticky="ew", pady=3)
        self.details = tk.Text(details, height=4, wrap="word", state="disabled")
        scroll = ttk.Scrollbar(details, command=self.details.yview)
        self.details.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.details.pack(side="left", fill="both", expand=True)
        self.refresh()

    def _sync(self):
        value = self.prompt_input.get("1.0", "end-1c")
        if value != self.controller.prompt:
            self.controller.set_prompt(value)
            return True
        return False

    def _changed(self, _event=None):
        if self.prompt_input.edit_modified():
            self.prompt_input.edit_modified(False)
            if self._sync():
                self.refresh()

    def refresh(self):
        c = self.controller
        r = c.result
        lines = ["분석 전 · 지원 카테고리: Technology / Abstract / Product Background"]
        if r is not None:
            lines = ["확인 완료" if c.can_generate else "분석 결과 · 수정 후 확인 필요"]
            for title, values in (("인식", r.recognized), ("기본값", r.defaults),
                                  ("경고", r.warnings), ("미지원", r.unsupported), ("오류", r.errors)):
                if values:
                    lines.append(title + ": " + ", ".join(values))
            if r.spec:
                lines.extend(f"{LABELS[k]}: {v}" for k, v in r.spec.to_dict().items() if k in LABELS)
                lines.append("고정 조건: " + ", ".join(r.spec.locked_fields))
            if c.edit_error:
                lines.append("편집 오류: " + c.edit_error)
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))
        self.details.configure(state="disabled")
        ready = bool(r and r.ready and not self.busy)
        self.edit_btn.configure(state="normal" if ready else "disabled")
        self.confirm_btn.configure(state="normal" if ready and not c.edit_error else "disabled")
        self.analyze_btn.configure(state="disabled" if self.busy else "normal")
        self.on_change()

    def set_busy(self, busy):
        self.busy = busy
        self.prompt_input.configure(state="disabled" if busy else "normal")
        self.refresh()

    def analyze(self):
        if self.busy:
            return
        self._sync()
        self.controller.analyze()
        self.refresh()

    def confirm(self):
        if self.busy:
            return
        self._sync()
        try:
            self.controller.confirm()
        except ValueError as exc:
            messagebox.showerror("분석 확인", str(exc), parent=self)
        self.refresh()

    def generate(self):
        if self._sync():
            self.refresh()
        if not self.busy and self.controller.can_generate:
            self.on_generate()

    def edit_dialog(self):
        if self.busy or not self.controller.result or not self.controller.result.ready:
            return
        original = self.controller.result.spec.to_dict()
        dialog = tk.Toplevel(self)
        dialog.title("장면 설정 편집")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        form = ttk.Frame(dialog, padding=12)
        form.pack(fill="both", expand=True)
        variables = {}
        ttk.Label(form, text="명시적으로 바꾼 값은 변형 시 고정됩니다.").grid(row=0, column=0, columnspan=4, sticky="w")
        for i, key in enumerate(LABELS):
            row, col = divmod(i, 2)
            col *= 2
            value = original[key]
            var = tk.BooleanVar(dialog, value=value) if type(value) is bool else tk.StringVar(dialog, value=str(value))
            variables[key] = var
            ttk.Label(form, text=LABELS[key]).grid(row=row+1, column=col, sticky="w", padx=3, pady=2)
            options = sorted(ENUMS[key]) if key in ENUMS else sorted(set().union(*OBJECTS.values())) if key == "object_kind" else (25,50,100) if key == "percent" else None
            if type(value) is bool:
                widget = ttk.Checkbutton(form, variable=var)
            elif options:
                widget = ttk.Combobox(form, textvariable=var, values=options, state="readonly", width=16)
            else:
                widget = ttk.Entry(form, textvariable=var, width=18)
            widget.grid(row=row+1, column=col+1, sticky="ew", padx=3, pady=2)
        bottom = (len(LABELS)+1)//2+1
        ratio = tk.StringVar(dialog, value=next((k for k,v in RATIOS.items() if v == (original["width"],original["height"])), "직접 지정"))
        ratio_box = ttk.Combobox(form, textvariable=ratio, values=tuple(RATIOS)+("직접 지정",), state="readonly", width=16)
        ttk.Label(form, text="비율 프리셋").grid(row=bottom,column=0,sticky="w")
        ratio_box.grid(row=bottom,column=1,sticky="ew")
        def apply_ratio(_event=None):
            if ratio.get() in RATIOS:
                w,h=RATIOS[ratio.get()]
                variables["width"].set(str(w))
                variables["height"].set(str(h))
        ratio_box.bind("<<ComboboxSelected>>", apply_ratio)
        def apply():
            try:
                changes = {}
                for key,var in variables.items():
                    old = original[key]
                    value = var.get()
                    if type(old) is int:
                        value = int(value)
                    elif type(old) is float:
                        value = float(value)
                    if value != old:
                        changes[key] = value
                self.controller.edit(changes)
            except (ValueError, tk.TclError) as exc:
                self.controller.confirmed = False
                self.controller.edit_error = str(exc)
                self.refresh()
                messagebox.showerror("설정 확인", str(exc), parent=dialog)
                return
            dialog.destroy()
            self.refresh()
        ttk.Button(form, text="적용", command=apply).grid(row=bottom+1,column=2,pady=6)
        ttk.Button(form, text="닫기", command=dialog.destroy).grid(row=bottom+1,column=3,pady=6)
