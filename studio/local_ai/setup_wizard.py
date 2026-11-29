"""First-use local setup; never starts, stops or downloads an engine implicitly."""
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, ttk

from .config import RuntimeConfig, PROFILES, load_runtime_config, save_runtime_config, validate_runtime
from .runtime import RuntimeController


def config_from_fields(fields):
    root, output = fields['root'].strip(), fields['output'].strip()
    checkpoint_root = fields.get('checkpoint_root', '').strip()
    if not output or (fields['managed'] and not root):
        raise ValueError('설치 및 출력 폴더를 선택하세요.')
    if not Path(output).is_absolute() or (root and not Path(root).is_absolute()):
        raise ValueError('절대 경로를 선택하세요.')
    try:
        port = int(fields['port'])
    except ValueError as exc:
        raise ValueError('포트는 1~65535 정수여야 합니다.') from exc
    return validate_runtime(RuntimeConfig(Path(root) if root else Path.home(), port,
                                         fields['profile'], fields['managed'], Path(output),
                                         Path(checkpoint_root) if checkpoint_root else None))


def check_connection(config):
    runtime = RuntimeController(config)
    stats = runtime.probe()
    runtime._check_device(stats)
    devices = ', '.join(d['type'] for d in stats['devices'])
    return f"연결 확인 · ComfyUI {stats['system']['comfyui_version']} · {devices} (모델 생성 미검증)"


class SetupWizard(ttk.Frame):
    def __init__(self, parent, *, config_path=None, on_saved=None):
        super().__init__(parent, padding=16)
        self.config_path = config_path
        self.on_saved = on_saved
        self.status = tk.StringVar(self, '먼저 설치 및 출력 경로를 선택하세요. 자동 다운로드는 하지 않습니다.')
        self.vars = {k: tk.StringVar(self, v) for k, v in
                     dict(root='', output='', port='8188', profile='GPU', checkpoint_root='').items()}
        self.vars['managed'] = tk.BooleanVar(self, False)
        self._results = Queue(maxsize=1)
        self._busy = False
        self._build()
        try:
            config = load_runtime_config(self.config_path)
        except (ValueError, OSError):
            self.status.set('저장된 설정을 읽을 수 없습니다. 드라이브 연결 또는 설정을 확인하세요.')
        else:
            if config is not None:
                for key, var in self.vars.items():
                    value = getattr(config, key)
                    var.set('' if value is None else value)
                self.status.set('저장된 설정 불러오기 완료 · 실제 연결은 별도 확인하세요.')

    def _build(self):
        self.columnconfigure(1, weight=1)
        ttk.Label(self, text='Local AI · 초기 설정', font=('TkDefaultFont', 16, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 12))
        ttk.Label(self, text='ComfyUI와 SDXL 모델은 별도로 설치해야 합니다.\n공식 설치 안내: docs.comfy.org/installation/comfyui_portable_windows\n모델 라이선스 및 출처를 확인하세요. 인터넷 연결 또는 클라우드 생성은 자동 사용하지 않습니다.', wraplength=700, justify='left').grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 12))
        ttk.Checkbutton(self, text='관리형 ComfyUI 설치 사용 (해제: 기존 로컬 서버)', variable=self.vars['managed']).grid(row=2, column=0, columnspan=3, sticky='w')
        for row, key, label in ((3, 'root', '설치 폴더'), (4, 'output', '출력 폴더')):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Entry(self, textvariable=self.vars[key]).grid(row=row, column=1, sticky='ew', padx=8)
            ttk.Button(self, text='찾아보기', command=lambda k=key: self.browse(k)).grid(row=row, column=2)
        ttk.Label(self, text='127.0.0.1 포트').grid(row=5, column=0, sticky='w')
        ttk.Entry(self, textvariable=self.vars['port']).grid(row=5, column=1, sticky='w', padx=8)
        ttk.Label(self, text='실행 프로필').grid(row=6, column=0, sticky='w', pady=5)
        ttk.Combobox(self, textvariable=self.vars['profile'], values=PROFILES, state='readonly').grid(row=6, column=1, sticky='w', padx=8)
        ttk.Label(self, text='추가 SDXL 모델 폴더 (관리형, 선택)').grid(row=7, column=0, sticky='w', pady=5)
        ttk.Entry(self, textvariable=self.vars['checkpoint_root']).grid(row=7, column=1, sticky='ew', padx=8)
        ttk.Button(self, text='찾아보기', command=lambda: self.browse('checkpoint_root')).grid(row=7, column=2)
        ttk.Label(self, text='외장 모델 폴더는 기존 파일을 옮기거나 수정하지 않습니다. 기존 서버 연결 모드에서는 비워 두고 서버에서 설정하세요.', wraplength=700).grid(row=8, column=0, columnspan=3, sticky='w')
        buttons = ttk.Frame(self)
        buttons.grid(row=9, column=0, columnspan=3, sticky='w', pady=12)
        self.save_button = ttk.Button(buttons, text='설정 저장', command=self.save)
        self.save_button.pack(side='left')
        self.probe_button = ttk.Button(buttons, text='기존 서버 연결 확인', command=self.probe)
        self.probe_button.pack(side='left', padx=8)
        ttk.Label(self, textvariable=self.status, wraplength=700, justify='left').grid(row=10, column=0, columnspan=3, sticky='w')

    def browse(self, key):
        selected = filedialog.askdirectory(parent=self)
        if selected:
            self.vars[key].set(selected)

    def current_config(self):
        return config_from_fields({k: var.get() for k, var in self.vars.items()})

    def save(self):
        if self._busy:
            return
        try:
            config = self.current_config()
            save_runtime_config(config, self.config_path)
        except (ValueError, OSError) as exc:
            self.status.set(f'설정 저장 실패 · {exc}')
            return
        self.status.set('설정 저장 완료 · 엔진 시작 및 모델 생성은 별도 단계입니다.')
        if self.on_saved is not None:
            self.on_saved(config)

    def probe(self):
        if self._busy:
            return
        try:
            config = self.current_config()
        except (ValueError, OSError) as exc:
            self.status.set(f'설정 확인 · {exc}')
            return
        self._busy = True
        self.probe_button.configure(state='disabled')
        self.save_button.configure(state='disabled')
        self.status.set('로컬 서버 확인 중… (실행 중인 서버만 조회)')
        Thread(target=self._probe_worker, args=(config, self._results), daemon=True).start()
        self.after(100, self._poll)

    @staticmethod
    def _probe_worker(config, results):
        try:
            result = check_connection(config)
        except (ValueError, RuntimeError, OSError) as exc:
            result = f'연결 실패 · {exc} · 설치, 포트, 실행 프로필을 확인하세요.'
        results.put_nowait(result)

    def _poll(self):
        try:
            result = self._results.get_nowait()
        except Empty:
            self.after(100, self._poll)
            return
        self._busy = False
        self.status.set(result)
        self.probe_button.configure(state='normal')
        self.save_button.configure(state='normal')
