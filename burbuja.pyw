# /// script
# requires-python = ">=3.12"
# dependencies = ["av", "numpy", "pillow", "sounddevice", "yt-dlp[default]"]
# ///
"""MFD (Music For Devs): reproductor flotante con espectro para carpetas de música."""
import ctypes
import json
import os
import random
import sys
import tempfile
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, simpledialog

import av
import numpy as np
import sounddevice as sd
from PIL import Image, ImageDraw, ImageFont

RATE = 44100
EXTS = {".m4a", ".mp3", ".flac", ".ogg", ".opus", ".wav", ".aac", ".wma"}
CONFIG = Path.home() / ".burbuja.json"
W, H, LIST_H, BARS = 200, 44, 200, 21
LIST_W = 330  # la lista es más ancha para que quepan los nombres
PEEK = 18  # franja que queda a la vista cuando está escondida
# nombre: (color izquierdo, color derecho)
THEMES = {"humo": ((34, 36, 40), (52, 55, 62)),
          "lavanda": ((108, 92, 214), (178, 112, 214)),
          "océano": ((30, 110, 170), (40, 165, 170)),
          "rosa": ((190, 84, 140), (232, 124, 130)),
          "bosque": ((42, 112, 96), (92, 148, 104))}


def scan(folder):
    return sorted((p for p in Path(folder).rglob("*") if p.suffix.lower() in EXTS),
                  key=lambda p: p.name.lower())


def grid(w, h):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5
    return x, y


def over(img, color, alpha):
    """Compone un color (con su mapa de opacidad) sobre una imagen premultiplicada."""
    a = np.clip(alpha, 0, 1)[..., None]
    img[..., :3] = color * a + img[..., :3] * (1 - a)
    img[..., 3:] = a + img[..., 3:] * (1 - a)


def bubble_image(w, h, theme, opacity):
    """Pompa de vidrio en forma de cápsula, de un solo tono: RGBA premultiplicado."""
    x, y = grid(w, h)
    u, r = h / 60, h * 0.5
    dx = x - np.clip(x, r, w - r)
    depth = np.where(y > h - r, r - np.hypot(dx, y - (h - r)),
                     np.minimum(x, w - x))  # distancia desde el borde visible
    left, right = (np.array(c, np.float32) / 255 for c in THEMES[theme])
    color = left + (right - left) * (x / w)[..., None]
    color = color * (1.04 - 0.30 * (y / h))[..., None]  # más claro arriba

    img = np.zeros((h, w, 4), np.float32)
    over(img, color, np.full((h, w), opacity, np.float32))
    rim = np.exp(-np.clip(depth, 0, None) / (3.2 * u))
    over(img, color * 0.35 + 0.65, rim * 0.45)  # canto luminoso
    edge = np.exp(-((depth - 3 * u) / (1.1 * u)) ** 2)
    glow = np.exp(-((((x - w * 0.5) / (w * 0.3)) ** 2) ** 2)) * (y > h * 0.6)
    over(img, np.ones(3, np.float32), edge * glow * 0.45)  # reflejo abajo
    img *= np.clip(depth + 0.5, 0, 1)[..., None]  # borde suavizado
    return img


def draw_spectrum(img, levels, unit, mid, tall):
    """Barras finas redondeadas, simétricas en vertical, con un halo suave."""
    h, w = img.shape[:2]
    x, y = grid(w, h)
    step, radius = 6 * unit, 1.5 * unit
    first = w / 2 - step * (len(levels) - 1) / 2
    index = np.clip(np.round((x - first) / step).astype(int), 0, len(levels) - 1)
    dx = x - (first + index * step)
    half = levels[index] * tall * unit / 2
    dist = np.hypot(dx, np.maximum(np.abs(y - mid * unit) - half, 0))
    inside = np.abs(x - w / 2) <= step * len(levels) / 2
    over(img, np.ones(3, np.float32), np.clip(radius - dist + 0.5, 0, 1) * 0.95 * inside)


def screen(img, color, alpha):
    """Mezcla tipo luz: donde las capas se cruzan, brillan."""
    a = np.clip(alpha, 0, 1)[..., None]
    img[..., :3] += color * a * (1 - img[..., :3])
    img[..., 3:] += a * (1 - img[..., 3:])


# color (pastel), ondulaciones, velocidad, desfase
WAVES = [((0.55, 0.78, 1.00), 1.7, 1.0, 0.0),
         ((0.78, 0.63, 0.94), 2.4, -0.9, 2.1),
         ((0.88, 0.90, 1.00), 3.1, 0.7, 4.2)]


def draw_waves(img, energy, phase, unit, mid, tall):
    """Tres ondas translúcidas que se cruzan, en tonos pastel."""
    h, w = img.shape[:2]
    x, y = grid(w, h)
    t = (x[0] / w - 0.5) * 2  # -1..1 a lo ancho
    envelope = np.clip(1 - (t / 0.9) ** 2, 0, None) ** 1.5  # se afina en las puntas
    distance = np.abs(y - mid * unit)
    edge = envelope[None, :] ** 0.4
    for (color, cycles, speed, offset), level in zip(WAVES, energy):
        swing = np.sin(np.pi * cycles * t + phase * speed + offset)
        half = envelope * (0.8 + level * tall * np.abs(swing) ** 1.3) * unit
        out = distance - half[None, :]
        color = np.array(color, np.float32)
        over(img, color, np.clip(0.5 - out, 0, 1) * 0.20 * edge)            # cuerpo
        over(img, color, np.exp(-(out / (0.75 * unit)) ** 2) * 0.62 * edge)  # filo
        over(img, color, np.exp(-np.clip(out, 0, None) / (3 * unit)) * 0.08 * edge)
    core = np.exp(-((y - mid * unit) / (0.5 * unit)) ** 2) * envelope[None, :]
    over(img, np.ones(3, np.float32), core * 0.45)


def icon(name, size):
    """Icono blanco dibujado al cuádruple y reducido, para bordes limpios."""
    s = size * 4
    image = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(image)
    w = max(1, round(s * 0.09))

    def poly(*points):
        d.polygon([(px * s, py * s) for px, py in points], fill=255)

    def line(*points):
        d.line([(px * s, py * s) for px, py in points], fill=255, width=w, joint="curve")

    def box(x1, y1, x2, y2):
        d.rounded_rectangle((x1 * s, y1 * s, x2 * s, y2 * s), radius=s * 0.05, fill=255)

    if name == "play":
        poly((0.28, 0.16), (0.82, 0.5), (0.28, 0.84))
    elif name == "pause":
        box(0.24, 0.18, 0.42, 0.82), box(0.58, 0.18, 0.76, 0.82)
    elif name == "next":
        poly((0.14, 0.24), (0.46, 0.5), (0.14, 0.76)), poly((0.46, 0.24), (0.78, 0.5), (0.46, 0.76))
        box(0.78, 0.24, 0.88, 0.76)
    elif name == "prev":
        poly((0.86, 0.24), (0.54, 0.5), (0.86, 0.76)), poly((0.54, 0.24), (0.22, 0.5), (0.54, 0.76))
        box(0.12, 0.24, 0.22, 0.76)
    elif name == "shuffle":
        line((0.12, 0.3), (0.3, 0.3), (0.6, 0.7), (0.76, 0.7))
        line((0.12, 0.7), (0.3, 0.7), (0.6, 0.3), (0.76, 0.3))
        poly((0.74, 0.17), (0.92, 0.3), (0.74, 0.43)), poly((0.74, 0.57), (0.92, 0.7), (0.74, 0.83))
    elif name == "list":
        for row in (0.27, 0.5, 0.73):
            line((0.16, row), (0.84, row))
    elif name == "folder":
        line((0.12, 0.25), (0.4, 0.25), (0.5, 0.36), (0.88, 0.36), (0.88, 0.78), (0.12, 0.78), (0.12, 0.25))
    elif name == "close":
        line((0.24, 0.24), (0.76, 0.76)), line((0.76, 0.24), (0.24, 0.76))
    return np.asarray(image.resize((size, size), Image.LANCZOS), np.float32) / 255


def text_mask(text, w, h, font, cx, cy):
    image = Image.new("L", (w, h), 0)
    ImageDraw.Draw(image).text((cx, cy), text, font=font, fill=255, anchor="mm")
    return np.asarray(image, np.float32) / 255


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def screen_area(x, y):
    """Zona útil (izquierda, arriba, derecha) del monitor que contiene el punto."""
    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = MONITORINFO(ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(info))
    return info.rcWork.left, info.rcWork.top, info.rcWork.right


def paint_layered(hwnd, pixels):
    """Pinta una ventana con transparencia por píxel (UpdateLayeredWindow)."""
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    for fn in (user32.GetDC, user32.GetWindowLongPtrW, gdi32.CreateCompatibleDC,
               gdi32.CreateDIBSection, gdi32.SelectObject):
        fn.restype = ctypes.c_void_p
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                           wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.DeleteObject.argtypes = gdi32.DeleteDC.argtypes = [ctypes.c_void_p]

    h, w = pixels.shape[:2]
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, pixels.tobytes(), pixels.nbytes)
    old = gdi32.SelectObject(memory, bitmap)
    user32.SetWindowLongPtrW(hwnd, -20, user32.GetWindowLongPtrW(hwnd, -20) | 0x80000)
    size, origin = wintypes.SIZE(w, h), wintypes.POINT(0, 0)
    blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)
    user32.UpdateLayeredWindow(hwnd, screen, None, ctypes.byref(size), memory,
                               ctypes.byref(origin), 0, ctypes.byref(blend), 2)
    gdi32.SelectObject(memory, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)


class Online:
    """Canción de YouTube: se reproduce por internet, sin guardarla."""

    def __init__(self, url, title):
        self.url, self.title = url, title


YDL = {"quiet": True, "no_warnings": True, "noprogress": True, "js_runtimes": {"node": {}}}


def youtube_list(link):
    import yt_dlp  # aquí, para no gastar RAM si solo usas carpetas
    with yt_dlp.YoutubeDL({**YDL, "extract_flat": "in_playlist"}) as ydl:
        info = ydl.extract_info(link.replace("music.youtube.com", "www.youtube.com"), download=False)
    entries = info.get("entries") or [info]
    tracks = [Online(e.get("webpage_url") or e["url"], e.get("title") or "sin título")
              for e in entries if e]
    return info.get("title") or "YouTube", tracks


CACHE = Path(tempfile.gettempdir()) / "mfd-cache"


def open_audio(track):
    """Las canciones en línea pasan por una caché temporal (el enlace directo da 403)."""
    if not isinstance(track, Online):
        return av.open(str(track))
    options = {**YDL, "format": "bestaudio[ext=m4a]/bestaudio",
               "outtmpl": str(CACHE / "%(id)s.%(ext)s")}
    import yt_dlp
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(track.url, download=True)
        current = Path(ydl.prepare_filename(info))
    for old in CACHE.iterdir():  # solo se conserva la que suena
        if old != current:
            try:
                old.unlink()
            except OSError:
                pass
    return av.open(str(current))


def decode(path):
    """Entrega bloques float32 estéreo (n, 2) del archivo o enlace."""
    with open_audio(path) as src:
        resampler = av.AudioResampler(format="flt", layout="stereo", rate=RATE)
        for frame in src.decode(audio=0):
            for out in resampler.resample(frame):
                data = out.to_ndarray().reshape(-1, 2)
                for i in range(0, len(data), 1024):
                    yield data[i:i + 1024]


class Engine(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.path, self.turn, self.paused = None, 0, False
        self.finished, self.failures = -1, 0
        self.alive = True
        self.block = np.zeros((1024, 2), np.float32)
        self.wake = threading.Event()

    def play(self, path):
        self.path, self.paused = path, False
        self.turn += 1
        self.wake.set()

    def stop(self):
        """Cierra el audio antes de salir (si no, PortAudio revienta al cerrar)."""
        self.alive = False
        self.turn += 1
        self.wake.set()
        self.join(timeout=2)

    def run(self):
        while self.alive:
            self.wake.wait()
            self.wake.clear()
            if not self.alive:
                break
            turn, path = self.turn, self.path
            try:
                with sd.OutputStream(samplerate=RATE, channels=2, dtype="float32") as out:
                    for block in decode(path):
                        while self.paused and turn == self.turn:
                            time.sleep(0.05)
                        if turn != self.turn:
                            break
                        self.block, self.failures = block, 0
                        out.write(np.ascontiguousarray(block))
            except Exception as e:  # archivo dañado o sin salida de audio: saltar
                print(getattr(path, "url", path), e, file=sys.stderr)
                self.failures += 1
                time.sleep(1)
            if turn == self.turn:
                self.finished = turn


BUTTONS = [("prev", 66), ("play", 100), ("next", 134)]


class App:
    def __init__(self, folder=None):
        try:
            saved = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.theme = saved.get("theme") if saved.get("theme") in THEMES else "humo"
        self.opacity = saved.get("opacity", 0.82)
        self.folder = str(folder or saved.get("folder") or Path.home() / "Music")

        self.engine = Engine()
        self.engine.start()
        self.tracks, self.index, self.shuffle, self.open = [], 0, False, False
        self.history, self.levels = [], np.zeros(BARS, np.float32)
        self.handled, self.hover, self.clicked = -1, False, False
        self.title, self.cache, self.last = "", {}, b""
        self.pending = None
        self.shift, self.stay_until = 0.0, time.time() + 4  # píxeles escondidos arriba
        self.energy, self.phase = np.zeros(3), 0.0
        self.peaks = np.full(3, 0.3)
        self.style = saved.get("style", "ondas")

        self.root = tk.Tk()
        self.root.title("MFD")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        dc = ctypes.windll.user32.GetDC(0)
        caps = ctypes.windll.gdi32.GetDeviceCaps
        px_per_cm = caps(dc, 8) / (caps(dc, 4) / 10)  # ancho en píxeles / ancho físico
        ctypes.windll.user32.ReleaseDC(0, dc)
        self.scale = px_per_cm * 4 / W * float(os.environ.get("MFD_ZOOM", 1))  # MFD_ZOOM: para capturas
        self.w, self.h = self.px(W), self.px(H)
        left, top, right = screen_area(0, 0)
        x = saved.get("x", (left + right - self.w) // 2)
        self.root.geometry(f"{self.w}x{self.h}")
        self.dock(x, top)
        self.root.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
        self.font = ImageFont.truetype("seguisb.ttf", max(9, self.px(11)))

        # la lista vive en su propia ventana, debajo de la burbuja
        self.popup = tk.Toplevel(self.root)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        self.popup.attributes("-topmost", True)
        self.popup.attributes("-alpha", 0.96)
        self.listbox = tk.Listbox(self.popup, fg="#e4e6ec", selectbackground="#8fb4ff",
                                  font=("Segoe UI", -max(10, self.px(10))), borderwidth=0,
                                  relief="flat", highlightthickness=0, activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=self.px(6), pady=self.px(6))
        self.listbox.bind("<Double-Button-1>", lambda e: self.pick())
        self.listbox.bind("<Return>", lambda e: self.pick())
        self.paint_list()

        self.root.bind("<ButtonPress-1>", self.grab)
        self.root.bind("<B1-Motion>", self.drag)
        self.root.bind("<ButtonPress-3>", self.show_menu)
        self.root.bind("<MouseWheel>", self.fade)
        self.root.bind_all("<space>", lambda e: self.toggle())
        self.root.bind_all("<Right>", lambda e: self.next())
        self.root.bind_all("<Left>", lambda e: self.prev())

        self.load(self.folder)
        self.tick()

    def px(self, v):
        return round(v * self.scale)

    # ---------- dibujo ----------
    def render(self):
        key = (self.theme, self.opacity)
        if self.cache.get("key") != key:
            self.cache = {"key": key, "base": bubble_image(self.w, self.h, self.theme, self.opacity)}
        if self.shift >= self.h - self.px(PEEK) - 1:
            return self.render_peek()
        img = self.cache["base"].copy()
        white = np.ones(3, np.float32)
        shade = np.zeros(3, np.float32)

        if self.hover:
            if ("text", self.title) not in self.cache:
                self.cache["text", self.title] = text_mask(self.title, self.w, self.h, self.font,
                                                           self.w / 2, self.px(13))
            mask = self.cache["text", self.title]
            over(img, shade, np.roll(mask, 1, axis=0) * 0.3)
            over(img, white, mask)
            size = self.px(12)
            for name, cx in BUTTONS:
                shape = "pause" if name == "play" and self.playing() else name
                if ("icon", shape) not in self.cache:
                    self.cache["icon", shape] = icon(shape, size)
                left, top = self.px(cx) - size // 2, self.px(30) - size // 2
                over(img[top:top + size, left:left + size], white, self.cache["icon", shape])
        else:
            if self.style == "ondas":
                draw_waves(img, self.energy, self.phase, self.scale, 22, 13.5)
            else:
                draw_spectrum(img, self.levels, self.scale, 22, 24)

        self.present(img[round(self.shift):])

    def render_peek(self):
        """Escondida: solo la franja de abajo, con las ondas en miniatura."""
        peek = self.px(PEEK)
        img = self.cache["base"][-peek:].copy()
        unit = self.scale * 0.65
        mid, tall = peek / 2 / unit, peek * 0.40 / unit
        if self.style == "ondas":
            draw_waves(img, self.energy, self.phase, unit, mid, tall)
        else:
            draw_spectrum(img, self.levels, unit, mid, tall * 2)
        self.present(img)

    def present(self, img):
        pixels = (np.clip(img, 0, 1)[..., [2, 1, 0, 3]] * 255).astype(np.uint8)
        data = pixels.tobytes()
        if data != self.last:
            self.last = data
            paint_layered(self.hwnd, pixels)

    def toggle_style(self):
        self.style = "barras" if self.style == "ondas" else "ondas"

    def paint_list(self):
        left, right = THEMES[self.theme]
        base = tuple(int(c * 0.78) for c in left)
        dark = "#%02x%02x%02x" % base
        self.popup.config(bg=dark)
        self.listbox.config(bg=dark, selectforeground="#14161c")

    def next_theme(self):
        names = list(THEMES)
        self.theme = names[(names.index(self.theme) + 1) % len(names)]
        self.paint_list()

    def fade(self, e):
        self.opacity = min(1.0, max(0.3, self.opacity + (0.05 if e.delta > 0 else -0.05)))

    # ---------- ratón ----------
    def grab(self, e):
        self.offset = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
        self.root.focus_force()
        x = (e.x_root - self.root.winfo_rootx()) / self.scale
        y = (e.y_root - self.root.winfo_rooty()) / self.scale
        self.clicked = False
        if self.hover and 21 <= y <= 40:
            name, cx = min(BUTTONS, key=lambda b: abs(b[1] - x))
            if abs(cx - x) <= 16:
                self.clicked = True
                {"prev": self.prev, "play": self.toggle, "next": self.next}[name]()

    def show_menu(self, e):
        """Clic derecho: todo lo que no necesita estar a la vista."""
        self.build_menu().tk_popup(e.x_root, e.y_root)

    def build_menu(self):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Abrir carpeta…", command=self.choose)
        menu.add_command(label="Enlace de YouTube…", command=self.ask_link)
        menu.add_command(label="Ocultar lista" if self.open else "Ver lista", command=self.toggle_list)
        menu.add_command(label=("✓ " if self.shuffle else "") + "Aleatorio", command=self.toggle_shuffle)
        menu.add_command(label="Cambiar color", command=self.next_theme)
        menu.add_command(label="Ver barras" if self.style == "ondas" else "Ver ondas",
                         command=self.toggle_style)
        menu.add_separator()
        menu.add_command(label="Cerrar MFD", command=self.quit)
        return menu

    def dock(self, x, y):
        """Pega la burbuja al borde superior sin dejar que se salga por los lados."""
        left, top, right = screen_area(x + self.w // 2, y)
        x = min(max(x, left), right - self.w)
        self.x = x
        self.root.geometry(f"+{x}+{top}")

    def drag(self, e):
        if not self.clicked:  # solo se desliza a lo largo del borde
            self.dock(e.x_root - self.offset[0], e.y_root)
            self.root.update_idletasks()
            self.place_list()

    def place_list(self):
        if self.open:
            width = self.px(LIST_W)
            self.popup.geometry(f"{width}x{self.px(LIST_H)}+{self.root.winfo_x() + (self.w - width) // 2}"
                                f"+{self.root.winfo_y() + self.h + self.px(4)}")

    # ---------- reproducción ----------
    def playing(self):
        return self.engine.path is not None and not self.engine.paused

    def choose(self):
        folder = filedialog.askdirectory(initialdir=Path.home() / "Music", parent=self.root)
        if folder:
            self.load(folder)

    def ask_link(self):
        link = simpledialog.askstring("MFD", "Pega el enlace de una canción o lista de YouTube:",
                                      parent=self.root)
        if link and link.strip().startswith("https://"):
            self.load(link.strip())

    def load(self, source):
        if not source.__str__().startswith("https://"):
            self.use(str(source), Path(source).name, scan(source))
            return
        self.show("Cargando de YouTube…")

        def work():  # en otro hilo para no congelar la burbuja
            try:
                self.pending = (source, *youtube_list(source))
            except Exception as e:
                print(source, e, file=sys.stderr)
                self.pending = (source, "No pude abrir el enlace", [])

        threading.Thread(target=work, daemon=True).start()

    def use(self, source, label, tracks):
        if not tracks:
            self.show(label if str(source).startswith("https://") else "Elige una carpeta con música")
            return
        self.tracks, self.history, self.index = tracks, [], 0
        self.listbox.delete(0, "end")
        self.listbox.insert("end", *(self.name(p) for p in tracks))
        self.folder = source
        self.save()
        self.engine.turn += 1  # detener lo anterior
        self.engine.path = None
        self.show(f"{label}: {len(tracks)} canciones")

    def save(self):
        data = {"folder": self.folder, "theme": self.theme, "opacity": round(self.opacity, 2), "style": self.style, "x": self.x}
        CONFIG.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def name(path):
        return path.title if isinstance(path, Online) else path.stem.rsplit(" [", 1)[0]

    def show(self, text):
        if len(text) > 30 and " - " in text:
            text = text.split(" - ", 1)[1]  # si no cabe, solo el título sin el artista
        self.title = text if len(text) <= 30 else text[:29] + "…"
        self.cache = {k: v for k, v in self.cache.items() if not (isinstance(k, tuple) and k[0] == "text")}

    def start(self, index):
        self.index = index % len(self.tracks)
        self.engine.play(self.tracks[self.index])
        self.stay_until = max(self.stay_until, time.time() + 3)
        self.show(self.name(self.tracks[self.index]))
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(self.index)
        self.listbox.see(self.index)

    def toggle(self):
        if not self.tracks:
            return
        if self.engine.path is None:
            self.start(random.randrange(len(self.tracks)) if self.shuffle else self.index)
        else:
            self.engine.paused = not self.engine.paused

    def next(self):
        if not self.tracks:
            return
        self.history.append(self.index)
        step = random.randrange(1, max(2, len(self.tracks))) if self.shuffle else 1
        self.start(self.index + step)

    def prev(self):
        if self.tracks:
            self.start(self.history.pop() if self.history else self.index - 1)

    def pick(self):
        if self.listbox.curselection():
            self.history.append(self.index)
            self.start(self.listbox.curselection()[0])

    def toggle_shuffle(self):
        self.shuffle = not self.shuffle

    def toggle_list(self):
        self.open = not self.open
        self.visited, self.left_at = False, time.time()
        if self.open:
            self.popup.deiconify()
            self.place_list()
        else:
            self.popup.withdraw()

    def spectrum(self):
        """Niveles 0..1 por banda (graves a la izquierda), en escala de decibelios."""
        target = np.zeros(BARS, np.float32)
        if self.playing():
            mono = self.engine.block.mean(axis=1)
            if len(mono) > 64:
                spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)), 4096)) / (len(mono) / 4)
                freqs = np.fft.rfftfreq(4096, 1 / RATE)
                bands = np.interp(np.geomspace(50, 14000, BARS), freqs, spec)
                tilt = np.linspace(-9, 18, BARS)  # los agudos traen menos energía
                target[:] = np.clip((20 * np.log10(bands + 1e-6) + tilt + 52) / 46, 0, 1)
                target[:] = np.convolve(np.pad(target, 1, "edge"), [0.2, 0.6, 0.2], "valid")
        # sube rápido y cae despacio
        rising = target > self.levels
        self.levels = np.where(rising, self.levels + (target - self.levels) * 0.65,
                               self.levels + (target - self.levels) * 0.22).astype(np.float32)
        self.animate()

    def animate(self):
        """Las ondas siguen el volumen con calma, sin saltos."""
        bands = np.array([self.levels[:6].mean(), self.levels[6:14].mean(), self.levels[14:].mean()])
        # ganancia automática: las canciones suaves también se mueven
        self.peaks = np.maximum(bands, np.maximum(self.peaks * 0.995, 0.25))
        target = np.clip((bands / self.peaks) ** 1.6, 0, 1)
        if not self.playing():
            target = np.array([0.12, 0.10, 0.08])  # en pausa respira suave
        self.energy += (target - self.energy) * np.where(target > self.energy, 0.24, 0.08)
        self.phase += 0.065 + 0.06 * self.energy[0]

    def watch_list(self):
        """La lista se cierra apenas el mouse sale de ella (y de la burbuja)."""
        if not self.open:
            return
        px, py = self.root.winfo_pointerxy()
        x, y = px - self.root.winfo_rootx(), py - self.root.winfo_rooty()
        edge = (self.px(LIST_W) - self.w) // 2
        inside = (-edge <= x < self.w + edge and self.h <= y < self.h + self.px(4 + LIST_H)) or \
                 (0 <= x < self.w and 0 <= y < self.h)
        now = time.time()
        if inside:
            self.visited, self.left_at = True, now
        # margen corto al salir; más largo si todavía no ha llegado a la lista
        elif now - self.left_at > (0.25 if self.visited else 3):
            self.toggle_list()

    def follow_mouse(self):
        """Escondida deja ver una línea; baja al acercar el mouse al borde."""
        px, py = self.root.winfo_pointerxy()
        x, y = px - self.root.winfo_rootx(), py - self.root.winfo_rooty()
        hidden = self.shift > self.h / 2
        margin = 0 if hidden else self.px(20)
        reach = self.px(10) if hidden else self.h + self.px(24)
        if -margin <= x < self.w + margin and 0 <= y < reach:
            self.stay_until = max(self.stay_until, time.time() + 0.8)
        shown = time.time() < self.stay_until or self.open or not self.tracks
        target = 0 if shown else self.h - self.px(PEEK)
        self.shift += (target - self.shift) * 0.35
        if abs(target - self.shift) < 1:
            self.shift = float(target)
        # arriba del todo se ven las ondas; al bajar el mouse sobre ella, los botones
        over_it = 0 <= x < self.w and self.px(8) <= y < self.h and not hidden
        self.hover = over_it or not self.tracks
        self.root.config(cursor="hand2" if self.hover else "")

    def tick(self):
        if self.engine.finished == self.engine.turn and self.handled != self.engine.turn:
            self.handled = self.engine.turn
            if self.engine.failures < 3:
                self.next()
            else:  # sin internet o sin audio: no recorrer toda la lista fallando
                self.engine.path, self.engine.failures = None, 0
                self.show("No se pudo reproducir")
        if self.pending:
            pending, self.pending = self.pending, None
            self.use(*pending)
        self.spectrum()
        self.watch_list()
        self.follow_mouse()
        self.render()
        if self.engine.alive:
            moving = 0 < self.shift < self.h - self.px(PEEK)
            self.root.after(33 if self.playing() or self.hover or moving else 90, self.tick)

    def quit(self):
        if self.tracks:
            self.save()
        self.engine.stop()
        self.root.after_idle(self.root.destroy)


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    App(sys.argv[1] if len(sys.argv) > 1 else None).root.mainloop()
