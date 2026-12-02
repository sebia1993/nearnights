"""Explicit Local AI session and generation controls; all Tk access on UI thread."""
from concurrent.futures import Future
from queue import Empty
from threading import Thread
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .options import GenerationOptions
from .batch_summary import selected_batch_summary
from .unknown_recovery import recovery_guidance
from .queue_status import queue_wait_guidance


def create_session():
    """Called on a background thread only after the user selects Connect."""
    from .config import data_directory, load_runtime_config
    from .runtime import RuntimeController
    from .client import ComfyClient
    from .jobs import JobStore
    from .outputs import OutputStore
    from .controller import JobController
    from .transport import JobWorker, ProgressTransport
    from .session import LocalAISession
    config = load_runtime_config()
    if config is None:
        raise ValueError('Save Local AI settings first')
    runtime = RuntimeController(config)
    store = JobStore(data_directory() / 'jobs.db')
    client = ComfyClient(config.port, endpoint_owner=runtime.owns_endpoint if config.managed else None)
    controller = JobController(client, store, runtime, OutputStore(config.output))
    transport = ProgressTransport(config.port, endpoint_owner=runtime.owns_endpoint if config.managed else None)
    session = LocalAISession(JobWorker(controller, transport), runtime)
    session.start()
    return session


def request_from_fields(fields):
    from .workflow import GenerationRequest, validate_request
    values = dict(fields)
    if not values['prompt_effective'].strip():
        values['prompt_effective'] = values['prompt_original']
    for key in ('width', 'height', 'steps', 'seed', 'count'):
        values[key] = int(values[key])
    values['cfg'] = float(values['cfg'])
    return validate_request(GenerationRequest(**values))


class LocalAIPanel(ttk.Frame):
    def __init__(self, parent, *, factory=create_session, auto_poll=True):
        super().__init__(parent, padding=12)
        self.factory = factory
        self.session = None
        self.launch = None
        self.pending = {}
        self.models = []
        self.jobs = {}
        self.steps = {}
        self.ticks = 0
        self.ready_seen = False
        self.exit_locked = False
        self.status = tk.StringVar(self, '설정 저장 후 연결하세요. 자동 실행하지 않습니다.')
        self.summary = tk.StringVar(self, '완료 0/0')
        self.batch_summary = tk.StringVar(self, '작업 선택 시 배치별 진행률 표시')
        self.recovery_status = tk.StringVar(self, '')
        self.queue_status = tk.StringVar(self, '')
        self.confirm_model = tk.BooleanVar(self, False)
        self.model_check = tk.StringVar(self, '공식 SDXL Base 1.0 파일 검사 미실시')
        self.vars = {k: tk.StringVar(self, v) for k, v in dict(model_id='', width='1024', height='1024', steps='20', cfg='7', seed='0', count='1').items()}
        self._build()
        self._buttons()
        if auto_poll:
            self.after(200, self._poll)

    def _build(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(6, weight=1)
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, sticky='ew')
        self.connect_button = ttk.Button(bar, text='연결 / 시작', command=self.connect)
        self.connect_button.pack(side='left')
        self.close_button = ttk.Button(bar, text='연결 종료', command=self.disconnect)
        self.close_button.pack(side='left', padx=6)
        self.models_button = ttk.Button(bar, text='모델 새로고침', command=lambda: self.send('models'))
        self.models_button.pack(side='left')
        ttk.Label(self, textvariable=self.status, wraplength=720).grid(row=1, column=0, sticky='w', pady=4)
        prompts = ttk.Frame(self)
        prompts.grid(row=2, column=0, sticky='ew')
        for col, (name, label) in enumerate((('original', '원문 프롬프트'), ('effective', '전달 프롬프트 (비우면 원문)'), ('negative', 'Negative prompt'))):
            prompts.columnconfigure(col, weight=1)
            ttk.Label(prompts, text=label).grid(row=0, column=col, sticky='w')
            widget = tk.Text(prompts, height=3, width=20, wrap='word')
            widget.grid(row=1, column=col, sticky='ew', padx=(0, 4))
            setattr(self, name, widget)
        options = ttk.Frame(self)
        options.grid(row=3, column=0, sticky='ew', pady=4)
        ttk.Label(options, text='SDXL 모델 (파일/호환성 미검증)').grid(row=0, column=0, sticky='w')
        self.model_box = ttk.Combobox(options, textvariable=self.vars['model_id'], state='readonly')
        self.model_box.grid(row=0, column=1, columnspan=5, sticky='ew')
        self.model_box.bind('<<ComboboxSelected>>', self._model_selected)
        for col, (key, label) in enumerate((('width', '너비'), ('height', '높이'), ('steps', 'Steps'), ('cfg', 'CFG'), ('seed', 'Seed'), ('count', '수량'))):
            options.columnconfigure(col, weight=1)
            ttk.Label(options, text=label).grid(row=1, column=col, sticky='w')
            ttk.Entry(options, textvariable=self.vars[key], width=8).grid(row=2, column=col, sticky='ew', padx=(0, 4))
        self.generation_options = GenerationOptions(options, self.vars, self.status)
        self.generation_options.grid(row=3, column=0, columnspan=6, sticky='w', pady=4)
        self.verify_button = ttk.Button(options, text='공식 SDXL 파일 검사', command=self.verify_model)
        self.verify_button.grid(row=4, column=0, columnspan=2, sticky='w')
        ttk.Label(options, textvariable=self.model_check, wraplength=580).grid(row=4, column=2, columnspan=4, sticky='w')
        ttk.Checkbutton(self, text='선택 모델의 SDXL 호환성 및 사용권을 직접 확인했습니다.', variable=self.confirm_model).grid(row=4, column=0, sticky='w')
        actions = ttk.Frame(self)
        actions.grid(row=5, column=0, sticky='ew', pady=4)
        self.generate_button = ttk.Button(actions, text='생성 등록', command=self.generate)
        self.verified_generate_button = ttk.Button(actions, text='공식 검사 후 등록',
                                                   command=lambda: self.generate(verified=True))
        self.cancel_button = ttk.Button(actions, text='선택 취소 요청', command=self.cancel)
        self.retry_button = ttk.Button(actions, text='실패/취소 재시도', command=self.retry)
        self.recheck_button = ttk.Button(actions, text='불확실 작업 재확인', command=self.recheck_unknown)
        self.retire_button = ttk.Button(actions, text='미확인 보존·큐 재개', command=self.retire_unknown)
        for button in (self.generate_button, self.verified_generate_button, self.cancel_button, self.retry_button, self.recheck_button, self.retire_button):
            button.pack(side='left', padx=(0, 6))
        table = ttk.Frame(self)
        table.grid(row=6, column=0, sticky='nsew')
        self.tree = ttk.Treeview(table, columns=('job', 'status', 'seed', 'progress'), show='headings', selectmode='browse', height=6)
        for key, label, width in (('job', '작업 ID', 110), ('status', '상태', 170), ('seed', 'Seed', 150), ('progress', '확인 진행률', 120)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width)
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', self._selection_changed)
        results = ttk.Frame(self)
        results.grid(row=7, column=0, sticky='ew')
        ttk.Label(results, textvariable=self.summary).pack(side='left')
        self.preview_button = ttk.Button(results, text='선택 이미지 미리보기', command=self.preview)
        self.export_button = ttk.Button(results, text='PNG/JPEG 내보내기', command=self.export)
        self.export_button.pack(side='right')
        self.preview_button.pack(side='right', padx=4)
        ttk.Label(self, textvariable=self.batch_summary, wraplength=720).grid(row=8, column=0, sticky='w', pady=4)
        ttk.Label(self, textvariable=self.recovery_status, wraplength=720).grid(row=9, column=0, sticky='w')
        ttk.Label(self, textvariable=self.queue_status, wraplength=720).grid(row=10, column=0, sticky='w')

    def _model_selected(self, _event=None):
        self.confirm_model.set(False)
        self.model_check.set('공식 SDXL Base 1.0 파일 검사 미실시')
        self._buttons()

    def verify_model(self):
        model_id = self.vars['model_id'].get()
        if model_id not in self.models or 'verify_model' in self.pending or 'enqueue_verified' in self.pending:
            return
        if any(row['status'] not in ('completed', 'failed', 'cancelled', 'retired_unknown') for row in self.jobs.values()) or 'enqueue' in self.pending or 'retry' in self.pending:
            self.model_check.set('미완료 작업이 없는 상태에서 검사하세요.')
            return
        self.send('verify_model', model_id)
        if 'verify_model' in self.pending:
            self.model_check.set('파일 읽기/해시 검사 중 · 다운로드 없음 · 완료까지 대기')

    def connect(self):
        if self.exit_locked or self.launch is not None or (self.session is not None and not self.session.join()):
            return
        self.session = None
        self.pending.clear()
        self.ready_seen = False
        self.models, self.jobs, self.steps = [], {}, {}
        self.model_box.configure(values=[])
        self.vars['model_id'].set('')
        self.confirm_model.set(False)
        self.model_check.set('공식 SDXL Base 1.0 파일 검사 미실시')
        self.show_jobs([])
        self.launch = Future()
        future = self.launch
        # The background target must not retain the Tk panel itself.
        factory = self.factory
        def start():
            try:
                future.set_result(factory())
            except Exception as exc:
                future.set_exception(exc)
        try:
            Thread(target=start, name='NearNightsConnect', daemon=False).start()
        except RuntimeError:
            self.launch = None
            self.status.set('연결 스레드 시작 실패')
        else:
            self.status.set('로컬 세션 연결 준비 중…')
        self._buttons()

    def send(self, action, *args):
        if not self.session or self.session.state != 'ready' or action in self.pending or 'cancel_all' in self.pending or 'close' in self.pending or 'suspend_unknown' in self.pending or 'retire_unknown' in self.pending or 'verify_model' in self.pending or 'enqueue_verified' in self.pending or 'retry' in self.pending:
            return
        try:
            self.pending[action] = self.session.submit(action, *args)
        except (RuntimeError, ValueError):
            self.status.set('명령 접수 실패 · 세션 상태 확인')
        self._buttons()

    def generate(self, *, verified=False):
        if 'verify_model' in self.pending or 'enqueue_verified' in self.pending or 'enqueue' in self.pending or not self.session or self.session.state != 'ready' or 'close' in self.pending:
            return
        fields = {k: v.get() for k, v in self.vars.items()}
        if fields['model_id'] not in self.models or not self.confirm_model.get():
            self.status.set('모델 선택 및 호환성/사용권 확인이 필요합니다.')
            return
        for key, widget in (('prompt_original', self.original), ('prompt_effective', self.effective), ('negative', self.negative)):
            fields[key] = widget.get('1.0', 'end-1c')
        try:
            request = request_from_fields(fields)
        except (ValueError, TypeError):
            self.status.set('생성 설정 오류 · 프롬프트, 해상도, Steps, CFG, Seed, 수량을 확인하세요.')
            return
        if verified:
            if 'retry' in self.pending or any(
                    row['status'] not in ('completed', 'failed', 'cancelled', 'retired_unknown') for row in self.jobs.values()):
                self.status.set('공식 검사 후 등록은 미완료 작업이 없는 상태에서 가능합니다.')
                return
            self.send('enqueue_verified', request)
            if 'enqueue_verified' in self.pending:
                self.status.set('관리형 공식 SDXL 파일/런타임 검사 중 · 배치 등록 전 관측 · 자동 재시도 없음')
        else:
            self.send('enqueue', request)

    def selected(self):
        selection = self.tree.selection()
        return self.jobs.get(selection[0]) if selection else None

    def _selection_changed(self, _event=None):
        row = self.selected()
        self.batch_summary.set(selected_batch_summary(self.jobs.values(), row['id'] if row else None))
        self.recovery_status.set(recovery_guidance(row))
        self._buttons()

    def cancel(self):
        row = self.selected()
        if row and row['status'] in ('queued', 'unknown', 'submitted', 'running') and not row['cancel_requested']:
            self.send('cancel', row['id'])

    def recheck_unknown(self):
        row = self.selected()
        if row and row['status'] == 'unknown' and not self.exit_locked:
            self.send('recheck_unknown', row['id'])
            if 'recheck_unknown' in self.pending:
                self.status.set('기존 작업 재확인 중 · 새 생성 요청 없음')

    def retire_unknown(self):
        row = self.selected()
        session = self.session
        if (not row or row['status'] != 'unknown' or self.exit_locked or not session
                or session.state != 'ready' or any(key != 'jobs' for key in self.pending)):
            return
        approved = messagebox.askyesno(
            '관리형 엔진 재시작 및 미확인 작업 보존',
            '먼저 기존 엔진의 큐/이력/로그를 확인하고 보존하세요.\n'
            '관리형 엔진의 큐가 비어 있고 기존 결과를 찾을 수 없을 때만 엔진을 재시작합니다. '
            '미확인 작업은 원래 결과를 확정하지 않고 그대로 보존하며 재시도할 수 없습니다.\n'
            '기존 대기 작업만 계속 실행합니다. 공유 엔진은 지원하지 않습니다. 진행할까요?', parent=self)
        current = self.selected()
        if (approved and self.session is session and current and current['id'] == row['id']
                and current['status'] == 'unknown' and not self.exit_locked
                and not any(key != 'jobs' for key in self.pending)):
            self.send('retire_unknown', row['id'])
            if 'retire_unknown' in self.pending:
                self.status.set('관리형 엔진 재시작 및 보존 처리 중 · 새 생성 요청 없음')

    def retry(self):
        row = self.selected()
        if row and row['status'] in ('failed', 'cancelled'):
            self.send('retry', row['id'])
            if 'retry' in self.pending:
                self.status.set('재시도 등록 중 · 공식 검사 이력 작업은 파일/런타임 재검사')

    def preview(self):
        row = self.selected()
        if row and row['status'] == 'completed':
            self.send('preview', row['id'])

    def export(self):
        row = self.selected()
        if not row or row['status'] != 'completed' or not self.session or self.session.state != 'ready' or 'export' in self.pending or 'close' in self.pending:
            return
        session = self.session
        dest = filedialog.asksaveasfilename(parent=self, defaultextension='.png',
                                           initialfile=row['id'] + '.png',
                                           filetypes=[('PNG', '*.png'), ('JPEG', '*.jpg *.jpeg')])
        # Dialogs run a nested Tk loop. Never export against a newly connected session.
        if dest and self.session is session and not self.exit_locked:
            self.send('export', row['id'], dest)

    def disconnect(self):
        if any(action in self.pending for action in ('close', 'suspend_unknown', 'retire_unknown', 'cancel_all', 'cancel', 'enqueue', 'verify_model', 'enqueue_verified', 'retry', 'recheck_unknown')):
            self.status.set('진행 중인 명령 처리 후 연결을 종료하세요.')
            return
        session = self.session
        unfinished = [row for row in self.jobs.values() if row['status'] not in ('completed', 'failed', 'cancelled', 'retired_unknown')]
        if unfinished:
            unknown = [row for row in unfinished if row['status'] == 'unknown']
            if len(unknown) == 1 and all(row['status'] in ('queued', 'unknown') for row in unfinished):
                preserve = messagebox.askyesno(
                    '불확실 작업 보존 종료',
                    '작업 결과는 미확인 상태로 남습니다. 대기 작업·원본·DB를 그대로 보존하고 연결을 종료할까요?\n'
                    '앱이 직접 실행한 관리형 엔진만 종료합니다(엔진의 메모리 이력이 사라질 수 있음). '
                    '공유 서버는 종료하지 않습니다. 다시 연결하면 기존 작업부터 확인하며 자동 재전송하지 않습니다.\n'
                    '아니요: 기존 대기/취소 절차를 사용합니다.', parent=self)
                if self.session is not session or self.exit_locked or any(action in self.pending for action in (
                        'close', 'suspend_unknown', 'retire_unknown', 'cancel_all', 'cancel', 'enqueue', 'verify_model',
                        'enqueue_verified', 'retry', 'recheck_unknown')):
                    return
                if preserve:
                    self.send('suspend_unknown', unknown[0]['id'])
                    return
            if all(row.get('cancel_requested') for row in unfinished):
                self.status.set('취소 확인 대기 · 엔진 결과를 확인한 후 다시 종료하세요.')
                return
            cancel = messagebox.askyesno('로컬 AI 종료', '미완료 작업을 모두 취소 요청할까요?\n아니요: 작업 완료를 기다립니다.\n실행 중/불확실 작업은 엔진 확인 전 종료되지 않습니다.', parent=self)
            if self.session is not session or self.exit_locked or any(action in self.pending for action in ('close', 'suspend_unknown', 'retire_unknown', 'cancel_all', 'cancel', 'enqueue', 'verify_model', 'enqueue_verified', 'retry', 'recheck_unknown')):
                return
            if cancel:
                self.send('cancel_all')
            else:
                self.status.set('작업 완료를 기다린 후 다시 종료하세요.')
            return
        self.send('close')

    def can_exit(self):
        if self.launch is not None:
            self.status.set('연결 준비 중에는 종료할 수 없습니다.')
            return False
        if self.session is None or self.session.join():
            return True
        self.disconnect()
        return False

    def _buttons(self):
        ready = self.session is not None and self.session.state == 'ready' and 'close' not in self.pending and 'suspend_unknown' not in self.pending and 'retire_unknown' not in self.pending and 'cancel_all' not in self.pending and 'verify_model' not in self.pending and 'enqueue_verified' not in self.pending and 'retry' not in self.pending and not self.exit_locked
        connectable = self.launch is None and (self.session is None or self.session.join()) and not self.exit_locked
        row = self.selected()
        completed = ready and row and row['status'] == 'completed'
        self.verify_button.configure(state='normal' if ready and self.vars['model_id'].get() in self.models and not any(r['status'] not in ('completed', 'failed', 'cancelled', 'retired_unknown') for r in self.jobs.values()) and 'enqueue' not in self.pending and 'retry' not in self.pending else 'disabled')
        self.verified_generate_button.configure(state='normal' if ready and bool(self.models)
            and 'enqueue' not in self.pending and 'retry' not in self.pending
            and not any(r['status'] not in ('completed', 'failed', 'cancelled', 'retired_unknown') for r in self.jobs.values()) else 'disabled')
        self.recheck_button.configure(state='normal' if ready and row and row['status'] == 'unknown' and 'recheck_unknown' not in self.pending else 'disabled')
        self.retire_button.configure(state='normal' if ready and row and row['status'] == 'unknown' and not any(key != 'jobs' for key in self.pending) else 'disabled')
        self.preview_button.configure(state='normal' if completed and 'preview' not in self.pending else 'disabled')
        self.export_button.configure(state='normal' if completed and 'export' not in self.pending else 'disabled')
        for button, enabled in ((self.connect_button, connectable), (self.close_button, ready), (self.models_button, ready and 'models' not in self.pending), (self.generate_button, ready and bool(self.models) and 'enqueue' not in self.pending), (self.cancel_button, ready and row and row['status'] in ('queued', 'unknown', 'submitted', 'running') and not row['cancel_requested'] and 'cancel' not in self.pending), (self.retry_button, ready and row and row['status'] in ('failed', 'cancelled') and 'retry' not in self.pending)):
            button.configure(state='normal' if enabled else 'disabled')

    def show_jobs(self, rows):
        self.queue_status.set(queue_wait_guidance(rows))
        self.jobs = {row['id']: row for row in rows}
        self.steps = {key: value for key, value in self.steps.items() if key in self.jobs and self.jobs[key]['status'] in ('submitted', 'running')}
        for key in self.tree.get_children():
            if key not in self.jobs:
                self.tree.delete(key)
        for key, row in self.jobs.items():
            progress = '완료' if row['status'] == 'completed' else self.steps.get(key, '—')
            state = ('미확인 보존' if row['status'] == 'retired_unknown' else row['status']) + (' / 취소 요청' if row['cancel_requested'] else '')
            values = (key[:12], state, row['request'].seed, progress)
            if self.tree.exists(key):
                self.tree.item(key, values=values)
            else:
                self.tree.insert('', 'end', iid=key, values=values)
        self.summary.set(f"완료 {sum(r['status'] == 'completed' for r in rows)}/{len(rows)} · 누적 작업 기준")
        self._selection_changed()

    def poll_once(self):
        if self.launch is not None and self.launch.done():
            future, self.launch = self.launch, None
            try:
                self.session = future.result()
            except Exception:
                self.status.set('연결 준비 실패 · 저장 설정, 설치, 출력 경로를 확인하세요.')
        session = self.session
        if session is None:
            self._buttons()
            return
        for action, future in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[action]
            try:
                result = future.result()
            except Exception:
                if action == 'jobs':
                    self.queue_status.set('대기 상태 조회 실패 · 이전 조회 결과는 현재 상태가 아닙니다.')
                    continue
                if action == 'verify_model':
                    self.model_check.set('검사 실패 · 관리형 모드, 모델 경로, 파일 크기/해시 확인')
                    continue
                if action == 'enqueue_verified':
                    self.status.set('공식 검사 후 등록 실패 · 관리형 모드, 파일 해시 및 런타임 확인 · 자동 등록 없음')
                    continue
                if action == 'enqueue':
                    self.status.set('등록 실패 · 엔진 연결 및 런타임 정보 확인 · 자동 등록 없음')
                    continue
                if action == 'retire_unknown':
                    self.status.set('보존·큐 재개 거부 · 관리형 엔진, 기존 증거 및 연결 상태 확인 · 자동 재시도 없음')
                    continue
                if action in ('preview', 'export'):
                    self.status.set('이미지 확인/내보내기 실패 · 파일, 경로 및 기존 파일 충돌 확인')
                    continue
                self.status.set('종료 거부 · 미완료 작업 또는 엔진 상태를 확인하세요.' if action in ('close', 'suspend_unknown') else '명령 실패 · 작업 상태 확인 (자동 재시도 없음)')
                continue
            if action == 'models':
                self.models = list(result)
                self.model_box.configure(values=self.models)
                self.confirm_model.set(False)
                self.model_check.set('공식 SDXL Base 1.0 파일 검사 미실시')
                if self.vars['model_id'].get() not in self.models:
                    self.vars['model_id'].set('')
                self.status.set('모델 목록 조회 완료 · 실제 호환성 및 로딩 미검증' if self.models else '모델 없음 · SDXL 설치 경로를 확인하세요.')
            elif action == 'verify_model':
                from .provenance import match_official_sdxl
                try:
                    ref = match_official_sdxl(result)
                    if result.model_id != self.vars['model_id'].get():
                        raise ValueError('Selection changed')
                except (ValueError, AttributeError):
                    self.model_check.set('선택 변경 또는 검증 결과 불일치 · 다시 검사하세요.')
                else:
                    self.model_check.set(f'검사 시점 공식 파일 일치 · {ref.license_id} · 엔진 로딩/사용권 확인 별도')
            elif action == 'enqueue_verified':
                self.status.set('등록 전 파일/런타임 관측값 저장 · 배치는 공통 시점 · 실제 모델 로딩 검증 별도')
            elif action == 'enqueue':
                self.status.set('등록 전 런타임 관측값 저장 · 모델 해시/사용권/로딩 미검증')
            elif action == 'jobs':
                self.show_jobs(result)
            elif action == 'preview':
                row = self.selected()
                if row and row['id'] == result.job_id and row['status'] == 'completed':
                    try:
                        from .results import show_preview
                        show_preview(self, result)
                    except (ValueError, OSError, tk.TclError):
                        self.status.set('미리보기 오류 · 이미지 상태 확인')
                    else:
                        self.status.set('검증된 저장 이미지 미리보기')
            elif action == 'export':
                self.status.set('이미지 내보내기 완료 · 원본 유지')
            elif action == 'recheck_unknown':
                self.status.set('기존 작업 이력 재확인 완료 · 자동 재전송 없음')
                self.send('jobs')
            elif action == 'retire_unknown':
                self.status.set('미확인 작업 보존 · 결과 판정 아님 · 기존 대기 작업 재개')
                self.send('jobs')
            elif action == 'cancel_all':
                self.status.set('전체 취소 요청 기록 · 실행/불확실 작업 확인 후 다시 종료하세요.')
                self.send('jobs')
            elif action in ('close', 'suspend_unknown'):
                self.status.set('연결 종료 요청 완료 · 불확실 작업은 보존')
            else:
                self.status.set('명령 접수 완료 · 작업 상태를 확인하세요.')
        for _ in range(64):
            try:
                event = session.events.get_nowait()
            except Empty:
                break
            row = self.jobs.get(event.get('job_id'))
            if row and row['status'] in ('submitted', 'running') and type(event.get('step')) is int and event.get('steps') == row['request'].steps and 0 <= event['step'] <= event['steps']:
                self.steps[row['id']] = f"{event['step']}/{event['steps']}"
                self.tree.set(row['id'], 'progress', self.steps[row['id']])
        if session.state == 'ready':
            if not self.ready_seen:
                self.ready_seen = True
                self.send('models')
                self.send('jobs')
            elif self.ticks % 5 == 0:
                self.send('jobs')
        elif session.state == 'failed':
            self.queue_status.set('')
            self.status.set('세션 실패 · 엔진/저장 경로/작업 DB를 확인하세요. 자동 재실행하지 않습니다.')
        elif session.state == 'closed':
            self.queue_status.set('')
            self.status.set('연결 종료 · 다시 연결하려면 설정을 확인하세요.')
        self.ticks += 1
        self._buttons()

    def _poll(self):
        self.poll_once()
        self.after(200, self._poll)
