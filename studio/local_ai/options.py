"""Explicit resolution presets and random starting seed for a serial batch."""
from secrets import randbelow
from tkinter import ttk

PRESETS = {f'{w} × {h}': (w, h) for w, h in (
    (512, 512), (1024, 1024), (1216, 832), (832, 1216), (1344, 768), (768, 1344))}


def random_start_seed(count):
    """Choose a uint64 base seed with room for count - 1 increments."""
    count = int(count)
    if not 1 <= count <= 100:
        raise ValueError('Invalid image count')
    return randbelow(2**64 - count + 1)


class GenerationOptions(ttk.Frame):
    def __init__(self, parent, fields, status):
        super().__init__(parent)
        self.fields = fields
        self.status = status
        ttk.Label(self, text='해상도 프리셋 적용').pack(side='left')
        self.preset = ttk.Combobox(self, values=tuple(PRESETS), state='readonly', width=16)
        self.preset.pack(side='left', padx=4)
        self.preset.bind('<<ComboboxSelected>>', self.apply_preset)
        self.random_button = ttk.Button(self, text='랜덤 시작 Seed', command=self.randomize)
        self.random_button.pack(side='left', padx=4)
        ttk.Label(self, text='이후 장마다 Seed +1').pack(side='left')

    def apply_preset(self, _event=None):
        size = PRESETS.get(self.preset.get())
        if size is not None:
            self.fields['width'].set(str(size[0]))
            self.fields['height'].set(str(size[1]))
            self.preset.set('')

    def randomize(self):
        try:
            seed = random_start_seed(self.fields['count'].get())
        except ValueError:
            self.status.set('랜덤 Seed 선택 전 생성 수량(1~100)을 확인하세요.')
            return
        self.fields['seed'].set(str(seed))
