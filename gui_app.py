#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🎵 Music Recognizer GUI - красивый интерфейс для распознавания музыки
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
import webbrowser
import requests
from datetime import datetime
import os
import sys
import json
import atexit
import ctypes
import hashlib
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from music_recognizer import (
    MusicRecognizer,
    compute_track_dedupe_key,
    try_lastfm_scrobble,
    ensure_settings_file_exists,
)

ensure_settings_file_exists()

_gui_mutex_handle = None


def _ensure_single_gui_instance():
    """Гарантирует единственный инстанс GUI на Windows."""
    global _gui_mutex_handle
    if os.name != "nt":
        return True

    kernel32 = ctypes.windll.kernel32
    mutex_name = "Global\\MusicRecognizerGuiSingleton"
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    already_exists = kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS

    if already_exists:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass
        return False

    _gui_mutex_handle = handle

    def _cleanup():
        try:
            kernel32.ReleaseMutex(_gui_mutex_handle)
        except Exception:
            pass
        try:
            kernel32.CloseHandle(_gui_mutex_handle)
        except Exception:
            pass

    atexit.register(_cleanup)
    return True


class Theme:
    """
    Obsidian / broadcast: холодный графит, один «сигнальный» бирюзовый, без шаблонного золота.
    """
    # Фон и слои
    BG_APP = "#090b10"
    BG_DARK = "#090b10"
    BG_HEADER = "#0c1018"
    BG_SURFACE = "#0f141d"
    BG_CARD = "#151d2a"
    BG_ELEVATED = "#121a26"
    BG_INPUT = "#0a0e16"
    BG_HOVER = "#1c2738"
    BG_PILL = "#182030"
    BG_LIST_INSET = "#06080d"
    # Текст
    TEXT_PRIMARY = "#eef2f9"
    TEXT_SECONDARY = "#9aa8c2"
    TEXT_MUTED = "#5a6a86"
    # Сигнал / действия (бирюза — как индикатор «в эфире»)
    BRAND = "#2dd4bf"
    BRAND_DIM = "#0d9488"
    ACCENT = "#5eead4"
    ACCENT_SOFT = "#99f6e4"
    ACCENT_LINE = "#115e59"
    ACCENT_BLUE = "#38bdf8"
    ACCENT_GREEN = "#14b8a6"
    ACCENT_RED = "#fb7185"
    ACCENT_YELLOW = "#fcd34d"
    ACCENT_PURPLE = "#a78bfa"
    ACCENT_ORANGE = "#fb923c"
    BORDER = "#1e293b"
    BORDER_SUBTLE = "#283548"
    BORDER_FOCUS = "#334155"
    # Ссылки (бренды)
    LINK_SPOTIFY = "#1ed760"
    LINK_YT = "#ff0033"
    LINK_SC = "#ff5500"
    LINK_MONO = "#818cf8"
    # Шрифты
    FONT_DISPLAY = ("Segoe UI Variable", 20, "normal")
    FONT_WORDMARK = ("Segoe UI Semibold", 9)
    FONT_HEAD = ("Segoe UI Semibold", 11)
    FONT_BODY = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)
    FONT_TINY = ("Segoe UI", 8)
    FONT_CARD_TITLE = ("Segoe UI Semibold", 14)
    FONT_CARD_ARTIST = ("Segoe UI", 11)
    FONT_TIME = ("Consolas", 10)
    TEXT_ON_LIGHT_BTN = "#0a0f14"


def theme_setup_fonts(root):
    """Подбирает display-шрифт, если Segoe UI Variable недоступен."""
    try:
        import tkinter.font as tkfont

        families = set(tkfont.families(root))
    except Exception:
        families = set()
    if "Segoe UI Variable" in families:
        Theme.FONT_DISPLAY = ("Segoe UI Variable", 20, "normal")
    elif "Segoe UI" in families:
        Theme.FONT_DISPLAY = ("Segoe UI", 20, "normal")
    else:
        Theme.FONT_DISPLAY = ("Segoe UI", 18, "normal")


def _bind_flat_hover(btn, base_bg, hover_bg):
    """Лёгкий hover для плоских кнопок (tk.Button)."""
    def _in(_):
        btn.configure(bg=hover_bg)

    def _out(_):
        btn.configure(bg=base_bg)

    btn.bind("<Enter>", _in)
    btn.bind("<Leave>", _out)


def _normalize_track_id(tid):
    """id строки БД в int — SQLite и callback могут отличаться по типу."""
    if tid is None:
        return None
    try:
        return int(tid)
    except (TypeError, ValueError):
        return tid


# Обратная совместимость имён
ModernStyle = Theme


class TrackCard(tk.Frame):
    """Карточка трека: вертикальная полоса-состояние, обложка, ссылки-капсулы."""

    def __init__(
        self,
        parent,
        track_info,
        is_new=False,
        track_id=None,
        on_delete=None,
        on_dismiss=None,
        on_confirm=None,
        is_pending=False,
        **kwargs,
    ):
        super().__init__(parent, bg=Theme.BG_LIST_INSET, **kwargs)

        self.track_info = track_info
        self.track_id = track_id
        self.search_blob = (
            f"{track_info.get('artist', '')} {track_info.get('title', '')}"
        ).lower()
        self.on_delete = on_delete
        self.on_dismiss = on_dismiss
        self.on_confirm = on_confirm
        self.is_pending = is_pending

        if is_pending:
            stripe_bg = Theme.ACCENT_YELLOW
        elif is_new:
            stripe_bg = Theme.BRAND
        else:
            stripe_bg = Theme.BORDER_SUBTLE

        shell = tk.Frame(self, bg=Theme.BORDER_SUBTLE, padx=1, pady=1)
        shell.pack(fill="x")
        row = tk.Frame(shell, bg=Theme.BG_CARD)
        row.pack(fill="x")

        stripe = tk.Frame(row, width=4, bg=stripe_bg)
        stripe.pack(side="left", fill="y")
        stripe.pack_propagate(False)

        body = tk.Frame(row, bg=Theme.BG_CARD)
        body.pack(side="left", fill="both", expand=True)

        main_row = tk.Frame(body, bg=Theme.BG_CARD)
        main_row.pack(fill="x", padx=14, pady=(12, 10))
        cover_slot = tk.Frame(main_row, width=72, height=72, bg=Theme.BG_SURFACE)
        cover_slot.pack(side="left", padx=(0, 14))
        cover_slot.pack_propagate(False)
        text_block = tk.Frame(main_row, bg=Theme.BG_CARD)
        text_block.pack(side="left", fill="both", expand=True)

        top_frame = tk.Frame(text_block, bg=Theme.BG_CARD)
        top_frame.pack(fill="x")

        if is_pending:
            status = tk.Label(
                top_frame,
                text="  Ожидает  ",
                bg=Theme.BG_PILL,
                fg=Theme.ACCENT_YELLOW,
                font=Theme.FONT_TINY,
            )
        elif is_new:
            status_text = f"  Новый · #{track_id}  " if track_id else "  Новый  "
            status = tk.Label(
                top_frame,
                text=status_text,
                bg=Theme.BG_PILL,
                fg=Theme.BRAND,
                font=Theme.FONT_TINY,
            )
        else:
            status = tk.Label(
                top_frame,
                text="  В базе  ",
                bg=Theme.BG_PILL,
                fg=Theme.TEXT_MUTED,
                font=Theme.FONT_TINY,
            )
        status.pack(side="left")

        if is_pending and on_confirm:
            confirm_btn = tk.Label(
                top_frame,
                text=" Подтвердить ",
                bg=Theme.BRAND,
                fg=Theme.TEXT_ON_LIGHT_BTN,
                font=Theme.FONT_SMALL,
                padx=12,
                pady=4,
                cursor="hand2",
            )
            confirm_btn.pack(side="right", padx=(0, 8))
            confirm_btn.bind("<Button-1>", lambda e: on_confirm(self))
            confirm_btn.bind("<Enter>", lambda e: confirm_btn.configure(bg=Theme.BRAND_DIM))
            confirm_btn.bind("<Leave>", lambda e: confirm_btn.configure(bg=Theme.BRAND))

        delete_btn = tk.Label(
            top_frame,
            text="×",
            bg=Theme.BG_CARD,
            fg=Theme.TEXT_MUTED,
            font=("Segoe UI", 14),
            cursor="hand2",
            padx=4,
        )
        delete_btn.pack(side="right")
        delete_btn.bind("<Button-1>", self._on_delete_click)
        delete_btn.bind("<Enter>", lambda e: delete_btn.configure(fg=Theme.ACCENT_RED))
        delete_btn.bind("<Leave>", lambda e: delete_btn.configure(fg=Theme.TEXT_MUTED))

        time_label = tk.Label(
            top_frame,
            text=datetime.now().strftime("%H:%M"),
            bg=Theme.BG_CARD,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_TIME,
        )
        time_label.pack(side="right", padx=(0, 8))

        title = tk.Label(
            text_block,
            text=track_info.get("title", "Unknown"),
            bg=Theme.BG_CARD,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_CARD_TITLE,
            anchor="w",
        )
        title.pack(fill="x", pady=(8, 2))

        artist = tk.Label(
            text_block,
            text=track_info.get("artist", "Unknown"),
            bg=Theme.BG_CARD,
            fg=Theme.TEXT_SECONDARY,
            font=Theme.FONT_CARD_ARTIST,
            anchor="w",
        )
        artist.pack(fill="x")

        album = (track_info.get("album") or "").strip()
        if album:
            tk.Label(
                text_block,
                text=album,
                bg=Theme.BG_CARD,
                fg=Theme.TEXT_MUTED,
                font=Theme.FONT_SMALL,
                anchor="w",
            ).pack(fill="x", pady=(4, 0))

        links_frame = tk.Frame(text_block, bg=Theme.BG_CARD)
        links_frame.pack(fill="x", pady=(10, 0))

        url_cover = (track_info.get("cover_art_url") or "").strip()
        if url_cover:
            self._cover_photo = None
            self._load_cover_thumbnail(cover_slot, url_cover)
        else:
            tk.Label(
                cover_slot,
                text="♪",
                bg=Theme.BG_SURFACE,
                fg=Theme.BRAND_DIM,
                font=("Segoe UI", 22),
            ).place(relx=0.5, rely=0.5, anchor="center")

        monochrome_url = track_info.get("monochrome_url") or self._build_monochrome_url(
            track_info
        )
        if monochrome_url:
            self._create_link_button(
                links_frame, "Monochrome", monochrome_url, Theme.LINK_MONO
            )

        if track_info.get("spotify_url"):
            self._create_link_button(
                links_frame, "Spotify", track_info["spotify_url"], Theme.LINK_SPOTIFY
            )

        if track_info.get("soundcloud_url"):
            self._create_link_button(
                links_frame, "SoundCloud", track_info["soundcloud_url"], Theme.LINK_SC
            )

        if track_info.get("youtube_music_url"):
            self._create_link_button(
                links_frame, "YouTube Music", track_info["youtube_music_url"], Theme.LINK_YT
            )

    def _load_cover_thumbnail(self, parent, url):
        base = os.path.dirname(os.path.abspath(__file__))
        cache_dir = os.path.join(base, ".cover_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cache_key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:40]
        cache_path = os.path.join(cache_dir, cache_key + ".bin")

        def _job():
            try:
                import io
                from PIL import Image, ImageDraw, ImageTk

                raw = None
                if os.path.isfile(cache_path):
                    with open(cache_path, "rb") as f:
                        raw = f.read()
                if raw is None:
                    r = requests.get(
                        url, timeout=12, headers={"User-Agent": "MusicRecognizer/1"}
                    )
                    r.raise_for_status()
                    raw = r.content
                    try:
                        with open(cache_path, "wb") as f:
                            f.write(raw)
                    except OSError:
                        pass

                im = Image.open(io.BytesIO(raw)).convert("RGB")
                size = 72
                im = im.resize((size, size), Image.Resampling.LANCZOS)
                mask = Image.new("L", (size, size), 0)
                ImageDraw.Draw(mask).rounded_rectangle(
                    (0, 0, size, size), radius=12, fill=255
                )
                im = im.convert("RGBA")
                im.putalpha(mask)
                photo = ImageTk.PhotoImage(im)
                self.after(0, lambda p=photo: self._apply_cover_photo(parent, p))
            except Exception:
                pass

        threading.Thread(target=_job, daemon=True).start()

    def _apply_cover_photo(self, parent, photo):
        self._cover_photo = photo
        tk.Label(parent, image=photo, bg=Theme.BG_SURFACE).place(
            relx=0.5, rely=0.5, anchor="center"
        )

    @staticmethod
    def _build_monochrome_url(track_info):
        artist = track_info.get("artist", "").strip()
        title = track_info.get("title", "").strip()
        query = f"{artist} {title}".strip()
        if not query:
            return ""
        return f"https://monochrome.tf/search/{quote(query)}"

    def _create_link_button(self, parent, text, url, brand_color):
        btn = tk.Label(
            parent,
            text=text,
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_SECONDARY,
            font=Theme.FONT_TINY,
            padx=8,
            pady=4,
            cursor="hand2",
        )
        btn.pack(side="left", padx=(0, 5))
        btn.bind("<Button-1>", lambda e: webbrowser.open(url))
        btn.bind("<Enter>", lambda e: btn.configure(bg=brand_color, fg=Theme.TEXT_ON_LIGHT_BTN))
        btn.bind("<Leave>", lambda e: btn.configure(bg=Theme.BG_ELEVATED, fg=Theme.TEXT_SECONDARY))
    
    def _on_delete_click(self, event):
        """Удаление/сброс по клику на крестик"""
        if self.is_pending and self.on_dismiss:
            self.on_dismiss(self)
        elif self.on_delete:
            self.on_delete(self)


class MusicRecognizerApp:
    """Главное окно приложения"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Music Recognizer")
        self.root.geometry("900x780")
        self.root.minsize(560, 640)
        self.root.configure(bg=Theme.BG_APP)
        self.root.resizable(True, True)
        theme_setup_fonts(self.root)

        self.recognizer = MusicRecognizer(
            callback=self._on_track_recognized,
            status_callback=self._on_recognizer_status,
        )
        self.track_cards = []
        self.last_track_id = None
        self._last_deleted_snapshot = None

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=Theme.BG_INPUT,
            background=Theme.BG_ELEVATED,
            foreground=Theme.TEXT_PRIMARY,
            arrowcolor=Theme.TEXT_SECONDARY,
            bordercolor=Theme.BORDER,
            selectbackground=Theme.BG_HOVER,
            selectforeground=Theme.TEXT_PRIMARY,
            padding=(10, 6),
        )
        style.configure(
            "Vertical.TScrollbar",
            background=Theme.BG_ELEVATED,
            troughcolor=Theme.BG_LIST_INSET,
            bordercolor=Theme.BORDER_SUBTLE,
            arrowcolor=Theme.TEXT_MUTED,
        )
        
        # Загружаем настройки
        self.recognizer.reload_settings()

        saved_device = self._load_setting('loopback_device', None)
        if saved_device:
            self.recognizer.audio_capture.set_loopback_device(saved_device)
        
        self._create_ui()
        self._sync_tray_state()
        self._load_tracks_from_db(limit=50)
        self._ui_queue = []
        self._ui_idle_pending = False
        self._check_ui_queue()
        self._poll_db_updates()

    def _runtime_state_path(self):
        return os.path.join(os.path.dirname(__file__), "runtime_state.json")

    def _is_pid_alive(self, pid):
        try:
            os.kill(int(pid), 0)
            return True
        except Exception:
            return False

    def _is_external_tray_running(self):
        path = self._runtime_state_path()
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
            tray_running = bool(state.get("tray_running"))
            if tray_running:
                return True
        except Exception:
            pass
        return False

    def _sync_tray_state(self):
        if self._is_external_tray_running() and not self.recognizer.is_running:
            self.status_label.configure(
                text="Слушаю… (запущено из трея)",
                fg=Theme.BRAND,
            )

    def _on_recognizer_status(self, msg):
        """Фазы цикла из фонового потока — только через главный поток Tk."""
        self.root.after(0, lambda m=msg: self._apply_status_hint(m))

    def _apply_status_hint(self, msg):
        if not getattr(self.recognizer, "is_running", False):
            return
        if not self._load_setting("ui_status_hints", True):
            return
        try:
            self.status_label.configure(text=msg, fg=Theme.ACCENT_YELLOW)
        except tk.TclError:
            pass

    def _track_row_to_info(self, row):
        """Преобразует row из БД в dict для карточки."""
        if len(row) >= 10:
            (
                track_id,
                title,
                artist,
                album,
                spotify_url,
                soundcloud_url,
                youtube_music_url,
                monochrome_url,
                cover_art_url,
                _recognized_at,
            ) = row
        elif len(row) >= 9:
            (
                track_id,
                title,
                artist,
                album,
                spotify_url,
                soundcloud_url,
                youtube_music_url,
                monochrome_url,
                _recognized_at,
            ) = row
            cover_art_url = ""
        else:
            track_id, title, artist = row[0], row[1], row[2]
            album = spotify_url = soundcloud_url = youtube_music_url = monochrome_url = cover_art_url = ""
        monochrome_query = quote(f"{artist} {title}".strip()) if (artist or title) else ""
        return track_id, {
            "title": title,
            "artist": artist,
            "album": album or "",
            "cover_art_url": cover_art_url or "",
            "monochrome_url": monochrome_url
            or (
                f"https://monochrome.tf/search/{monochrome_query}"
                if monochrome_query
                else ""
            ),
            "spotify_url": spotify_url or "",
            "soundcloud_url": soundcloud_url or "",
            "youtube_music_url": youtube_music_url or "",
        }

    def _shown_track_ids(self):
        """id треков, которые уже есть в списке (источник истины — карточки, не отдельный set)."""
        s = set()
        for c in self.track_cards:
            if getattr(c, "is_pending", False):
                continue
            tid = _normalize_track_id(getattr(c, "track_id", None))
            if tid is not None:
                s.add(tid)
        return s

    def _reorder_track_cards_ui(self, scroll_top=False):
        """
        Порядок списка: pending сверху, затем по id строки БД по убыванию.
        Нужен после poll: иначе insert(0) подставляет старые id выше новых из очереди.
        """
        if not self.track_cards:
            return
        self.track_cards.sort(
            key=lambda c: (
                not getattr(c, "is_pending", False),
                -(_normalize_track_id(getattr(c, "track_id", None)) or 0),
            ),
        )
        self._apply_search()
        if scroll_top:
            try:
                self.canvas.yview_moveto(0)
            except tk.TclError:
                pass

    def _load_tracks_from_db(self, limit=50):
        """Первичная загрузка последних треков из БД в GUI."""
        try:
            tracks = self.recognizer.database.get_all_tracks(limit=limit)
            seen = self._shown_track_ids()
            for row in reversed(tracks):  # сначала старые, чтобы новые были сверху
                track_id, track_info = self._track_row_to_info(row)
                tid = _normalize_track_id(track_id)
                if tid in seen:
                    continue
                self._add_track_card(
                    track_info,
                    is_new=False,
                    track_id=track_id,
                    is_pending=False,
                    force_display=True
                )
                if tid is not None:
                    seen.add(tid)
        except Exception:
            pass
        else:
            self._reorder_track_cards_ui(scroll_top=True)

    def _poll_db_updates(self):
        """Периодически подхватывает новые треки, добавленные из трея."""
        try:
            tracks = self.recognizer.database.get_all_tracks(limit=50)
            shown = self._shown_track_ids()
            new_rows = [
                row for row in tracks if _normalize_track_id(row[0]) not in shown
            ]

            for row in reversed(new_rows):
                track_id, track_info = self._track_row_to_info(row)
                self._add_track_card(
                    track_info,
                    is_new=True,
                    track_id=track_id,
                    is_pending=False,
                    force_display=True
                )
            if new_rows:
                self._reorder_track_cards_ui(scroll_top=False)
        except Exception:
            pass
        finally:
            self.root.after(1000, self._poll_db_updates)
    
    def _create_ui(self):
        """Интерфейс: «студийная» сетка, бирюзовый сигнал, группы действий."""

        hero = tk.Frame(self.root, bg=Theme.BG_HEADER, height=3)
        hero.pack(fill="x")
        hero.pack_propagate(False)
        for c in ("#0f172a", "#134e4a", "#0f766e", "#134e4a", "#0f172a"):
            tk.Frame(hero, bg=c, height=1).pack(fill="x")

        shell = tk.Frame(self.root, bg=Theme.BG_APP)
        shell.pack(fill="both", expand=True)

        header_row = tk.Frame(shell, bg=Theme.BG_APP)
        header_row.pack(fill="x", padx=32, pady=(22, 6))
        title_block = tk.Frame(header_row, bg=Theme.BG_APP)
        title_block.pack(side="left", fill="y")
        tk.Label(
            title_block,
            text="SIGNAL · RECOGNITION",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_WORDMARK,
        ).pack(anchor="w")
        tk.Label(
            title_block,
            text="Music Recognizer",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_DISPLAY,
        ).pack(anchor="w", pady=(4, 0))
        tk.Label(
            title_block,
            text="Что играет в системе — Shazam и AudD в фоне",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(6, 0))

        self.status_label = tk.Label(
            header_row,
            text="Остановлено",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_SECONDARY,
            font=Theme.FONT_HEAD,
            wraplength=300,
            justify="right",
        )
        self.status_label.pack(side="right", anchor="ne")

        # Устройство
        device_shell = tk.Frame(shell, bg=Theme.BORDER_SUBTLE, padx=1, pady=1)
        device_shell.pack(fill="x", padx=32, pady=(18, 0))
        device_frame = tk.Frame(device_shell, bg=Theme.BG_SURFACE)
        device_frame.pack(fill="x")
        dev_inner = tk.Frame(device_frame, bg=Theme.BG_SURFACE)
        dev_inner.pack(fill="x", padx=18, pady=14)

        tk.Label(
            dev_inner,
            text="ВЫХОД ЗВУКА",
            bg=Theme.BG_SURFACE,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_TINY,
        ).pack(anchor="w")
        row1 = tk.Frame(dev_inner, bg=Theme.BG_SURFACE)
        row1.pack(fill="x", pady=(6, 0))

        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(
            row1,
            textvariable=self.device_var,
            state="readonly",
            font=Theme.FONT_BODY,
            width=50,
        )
        self.device_combo.pack(side="left", fill="x", expand=True)
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_changed)

        refresh_btn = tk.Button(
            row1,
            text="Обновить список",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            activeforeground=Theme.TEXT_PRIMARY,
            command=self._refresh_device_list,
        )
        refresh_btn.pack(side="left", padx=(10, 0))
        _bind_flat_hover(refresh_btn, Theme.BG_ELEVATED, Theme.BG_HOVER)

        self._refresh_device_list()

        controls = tk.Frame(shell, bg=Theme.BG_APP)
        controls.pack(fill="x", padx=32, pady=(16, 0))

        self.toggle_btn = tk.Button(
            controls,
            text="Слушать",
            bg=Theme.BRAND,
            fg=Theme.TEXT_ON_LIGHT_BTN,
            font=Theme.FONT_HEAD,
            relief="flat",
            padx=24,
            pady=11,
            cursor="hand2",
            activebackground=Theme.BRAND_DIM,
            activeforeground=Theme.TEXT_ON_LIGHT_BTN,
            command=self._toggle_recognition,
        )
        self.toggle_btn.pack(side="left")

        recognize_once_btn = tk.Button(
            controls,
            text="Один раз",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_BODY,
            relief="flat",
            padx=14,
            pady=10,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            activeforeground=Theme.TEXT_PRIMARY,
            command=self._recognize_once,
        )
        recognize_once_btn.pack(side="left", padx=(10, 0))

        health_btn = tk.Button(
            controls,
            text="Тест",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
            relief="flat",
            padx=12,
            pady=10,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._run_health_check,
        )
        health_btn.pack(side="left", padx=(8, 0))

        sep = tk.Frame(controls, bg=Theme.BORDER_SUBTLE, width=1)
        sep.pack(side="left", fill="y", padx=14, pady=8)

        export_box = tk.Frame(controls, bg=Theme.BG_SURFACE, highlightbackground=Theme.BORDER_SUBTLE, highlightthickness=1)
        export_box.pack(side="left", padx=(0, 12))
        export_inner = tk.Frame(export_box, bg=Theme.BG_SURFACE)
        export_inner.pack(padx=10, pady=6)
        tk.Label(
            export_inner,
            text="Экспорт",
            bg=Theme.BG_SURFACE,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_TINY,
        ).pack(side="left", padx=(0, 8))

        m3u_btn = tk.Button(
            export_inner,
            text="M3U",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_TINY,
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._export_m3u,
        )
        m3u_btn.pack(side="left", padx=(0, 4))
        json_btn = tk.Button(
            export_inner,
            text="JSON",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_TINY,
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._export_json,
        )
        json_btn.pack(side="left", padx=(0, 4))
        csv_btn = tk.Button(
            export_inner,
            text="CSV",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_TINY,
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._export_csv,
        )
        csv_btn.pack(side="left", padx=(0, 4))
        excel_btn = tk.Button(
            export_inner,
            text="Excel",
            bg=Theme.BRAND_DIM,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_TINY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            activebackground=Theme.BRAND,
            command=self._open_excel,
        )
        excel_btn.pack(side="left")

        stats_btn = tk.Button(
            controls,
            text="Статистика",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
            relief="flat",
            padx=12,
            pady=10,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._show_stats,
        )
        stats_btn.pack(side="right", padx=(4, 0))

        settings_btn = tk.Button(
            controls,
            text="Настройки",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
            relief="flat",
            padx=12,
            pady=10,
            cursor="hand2",
            activebackground=Theme.BG_HOVER,
            command=self._show_settings,
        )
        settings_btn.pack(side="right", padx=(4, 0))

        for b in (
            recognize_once_btn,
            health_btn,
            settings_btn,
            stats_btn,
            csv_btn,
            json_btn,
            m3u_btn,
        ):
            _bind_flat_hover(b, Theme.BG_ELEVATED, Theme.BG_HOVER)
        _bind_flat_hover(excel_btn, Theme.BRAND_DIM, Theme.BRAND)

        # Поиск
        search_shell = tk.Frame(shell, bg=Theme.BORDER_SUBTLE, padx=1, pady=1)
        search_shell.pack(fill="x", padx=32, pady=(16, 0))
        search_inner = tk.Frame(search_shell, bg=Theme.BG_INPUT)
        search_inner.pack(fill="x", padx=12, pady=10)
        tk.Label(
            search_inner,
            text="Поиск",
            bg=Theme.BG_INPUT,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_SMALL,
        ).pack(side="left", padx=(0, 10))
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(
            search_inner,
            textvariable=self.search_var,
            bg=Theme.BG_INPUT,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_BODY,
            insertbackground=Theme.TEXT_PRIMARY,
            relief="flat",
            highlightthickness=0,
        )
        search_entry.pack(side="left", fill="x", expand=True)
        search_entry.bind(
            "<FocusIn>",
            lambda e: search_shell.configure(bg=Theme.BORDER_FOCUS),
        )
        search_entry.bind(
            "<FocusOut>",
            lambda e: search_shell.configure(bg=Theme.BORDER_SUBTLE),
        )
        self.search_var.trace_add("write", lambda *_: self.root.after(80, self._apply_search))

        list_header = tk.Frame(shell, bg=Theme.BG_APP)
        list_header.pack(fill="x", padx=32, pady=(20, 8))

        tk.Label(
            list_header,
            text="ИСТОРИЯ",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_TINY,
        ).pack(side="left")

        undo_btn = tk.Button(
            list_header,
            text="Отменить удаление",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_TINY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._undo_delete,
        )
        undo_btn.pack(side="right", padx=(0, 12))
        _bind_flat_hover(undo_btn, Theme.BG_ELEVATED, Theme.BG_HOVER)

        self.count_label = tk.Label(
            list_header,
            text="0 треков в базе",
            bg=Theme.BG_APP,
            fg=Theme.BRAND,
            font=Theme.FONT_HEAD,
        )
        self.count_label.pack(side="right")

        list_inset = tk.Frame(shell, bg=Theme.BORDER_SUBTLE, padx=1, pady=1)
        list_inset.pack(fill="both", expand=True, padx=32, pady=(0, 28))
        self.tracks_container = tk.Frame(list_inset, bg=Theme.BG_LIST_INSET)
        self.tracks_container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(
            self.tracks_container, bg=Theme.BG_LIST_INSET, highlightthickness=0
        )
        scrollbar = ttk.Scrollbar(
            self.tracks_container, orient="vertical", command=self.canvas.yview
        )

        self.tracks_frame = tk.Frame(self.canvas, bg=Theme.BG_LIST_INSET)

        self._empty_placeholder = tk.Frame(self.tracks_frame, bg=Theme.BG_LIST_INSET)
        self._empty_glyph = tk.Label(
            self._empty_placeholder,
            text="♪",
            bg=Theme.BG_LIST_INSET,
            fg=Theme.ACCENT_LINE,
            font=("Segoe UI", 48),
        )
        self._empty_glyph.pack()
        self._empty_title = tk.Label(
            self._empty_placeholder,
            text="Пока пусто",
            bg=Theme.BG_LIST_INSET,
            fg=Theme.TEXT_SECONDARY,
            font=Theme.FONT_HEAD,
        )
        self._empty_title.pack(pady=(12, 0))
        self._empty_sub = tk.Label(
            self._empty_placeholder,
            text="Нажмите «Слушать» или «Один раз»",
            bg=Theme.BG_LIST_INSET,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_SMALL,
        )
        self._empty_sub.pack(pady=(6, 0))

        self.tracks_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )

        self._tracks_inner_window = self.canvas.create_window(
            (0, 0), window=self.tracks_frame, anchor="nw"
        )

        def _on_canvas_configure(event):
            self.canvas.itemconfigure(self._tracks_inner_window, width=max(event.width, 200))

        self.canvas.bind("<Configure>", _on_canvas_configure)
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Глобальный bind, но только если курсор над списком (не над комбобоксом и т.д.).
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)

        self._update_count()

    def _refresh_device_list(self):
        """Обновляет список loopback-устройств в дропдауне"""
        devices = self.recognizer.audio_capture.get_loopback_devices()
        auto_label = "🔄 Авто (системный default)"
        current = self.recognizer.audio_capture.get_current_loopback_name()
        names = [auto_label] + [d[0] for d in devices]
        self.device_combo['values'] = names

        if self.recognizer.audio_capture._manual_device and current:
            if current in names:
                self.device_var.set(current)
            else:
                self.device_var.set(auto_label)
        else:
            self.device_var.set(auto_label)

    def _on_device_changed(self, event=None):
        """Пользователь выбрал другое loopback-устройство"""
        selected = self.device_var.get()
        auto_label = "🔄 Авто (системный default)"
        if selected == auto_label:
            self.recognizer.audio_capture.set_loopback_device(None)
            self._save_setting('loopback_device', None)
        else:
            self.recognizer.audio_capture.set_loopback_device(selected)
            self._save_setting('loopback_device', selected)
        current = self.recognizer.audio_capture.get_current_loopback_name() or "?"
        self.status_label.configure(
            text=f"Источник: {current}", fg=Theme.ACCENT
        )

    def _on_mousewheel(self, event):
        if not self._wheel_over_track_list(event.widget):
            return
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _wheel_over_track_list(self, widget):
        """True, если курсор над списком треков (включая карточки), а не над комбобоксом и т.п."""
        targets = []
        for name in ("canvas", "tracks_container", "tracks_frame", "_empty_placeholder"):
            w = getattr(self, name, None)
            if w is not None:
                targets.append(w)
        w = widget
        try:
            while w is not None:
                if w in targets:
                    return True
                w = w.master
        except Exception:
            return False
        return False
    
    def _toggle_recognition(self):
        if not self.recognizer.is_running and self._is_external_tray_running():
            messagebox.showinfo(
                "Music Recognizer",
                "Распознавание уже запущено в трее.\n"
                "Остановите его в трее, если хотите запускать из GUI."
            )
            self.status_label.configure(
                text="Слушаю… (запущено из трея)",
                fg=Theme.BRAND,
            )
            return

        if self.recognizer.is_running:
            self.toggle_btn.configure(state="disabled", text="Останавливаю…")
            
            def do_stop():
                try:
                    self.recognizer.stop()
                except Exception:
                    pass
                self.root.after(0, self._on_stop_complete)
            
            threading.Thread(target=do_stop, daemon=True).start()
        else:
            self.recognizer.start()
            self.toggle_btn.configure(
                text="Стоп",
                bg=Theme.ACCENT_RED,
                fg=Theme.TEXT_ON_LIGHT_BTN,
                activebackground=Theme.ACCENT_RED,
                activeforeground=Theme.TEXT_ON_LIGHT_BTN,
            )
            self.status_label.configure(text="Слушаю системный звук…", fg=Theme.BRAND)
    
    def _on_stop_complete(self):
        """Вызывается когда stop() завершён (из фонового потока)"""
        try:
            self.toggle_btn.configure(
                state="normal",
                text="Слушать",
                bg=Theme.BRAND,
                fg=Theme.TEXT_ON_LIGHT_BTN,
                activebackground=Theme.BRAND_DIM,
                activeforeground=Theme.TEXT_ON_LIGHT_BTN,
            )
            self.status_label.configure(text="Остановлено", fg=Theme.TEXT_SECONDARY)
        except tk.TclError:
            pass  # Окно уже закрыто
    
    def _recognize_once(self):
        self.status_label.configure(text="Захват фрагмента…", fg=Theme.ACCENT_YELLOW)
        # Не вызывать root.update() — реентерабельность Tk и ложные зависания.

        def do_recognize():
            result = self.recognizer.recognize_once()

            def _apply_on_main():
                if result:
                    is_new, track_id = self.recognizer.database.add_track(result)
                    if is_new:
                        self.recognizer.reload_settings()
                        try_lastfm_scrobble(result, self.recognizer._settings)
                    self._ui_queue.append(("add_track", result, is_new, track_id, False))
                else:
                    self._ui_queue.append(("status", "Не распознано", Theme.ACCENT_RED))
                self._request_ui_flush()

            self.root.after(0, _apply_on_main)

        threading.Thread(target=do_recognize, daemon=True).start()
    
    def _open_excel(self):
        excel_path = os.path.abspath(self.recognizer.database.EXCEL_FILE)
        if os.path.exists(excel_path):
            os.startfile(excel_path)
        else:
            messagebox.showinfo("Info", "Excel file is empty. Recognize some tracks first!")

    def _export_csv(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("All", "*.*")],
            title="Экспорт CSV",
        )
        if not path:
            return
        try:
            n = self.recognizer.database.export_csv(path)
            messagebox.showinfo("Экспорт", f"Сохранено строк: {n}\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def _export_json(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All", "*.*")],
            title="Экспорт JSON",
        )
        if not path:
            return
        try:
            n = self.recognizer.database.export_json(path)
            messagebox.showinfo("Экспорт", f"Сохранено записей: {n}\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def _export_m3u(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".m3u",
            filetypes=[("M3U playlist", "*.m3u"), ("All", "*.*")],
            title="Экспорт M3U",
        )
        if not path:
            return
        try:
            n = self.recognizer.database.export_m3u(path)
            messagebox.showinfo("Экспорт", f"Записей в плейлисте: {n}\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def _run_health_check(self):
        self.status_label.configure(text="Проверка захвата…", fg=Theme.ACCENT_YELLOW)

        def _job():
            try:
                r = self.recognizer.run_health_check()
            except Exception as e:
                r = {"error": str(e)}
            self.root.after(0, lambda: self._health_done(r))

        threading.Thread(target=_job, daemon=True).start()

    def _health_done(self, r):
        if r.get("error"):
            messagebox.showerror("Тест", r["error"])
            self.status_label.configure(text="Ошибка проверки", fg=Theme.ACCENT_RED)
            return
        if not r.get("signal_ok"):
            msg = f"Сигнал слабый (уровень {r.get('level_2s', 0):.5f}). Проверь воспроизведение и loopback."
            messagebox.showwarning("Тест", msg)
            self.status_label.configure(text="Слабый сигнал", fg=Theme.ACCENT_YELLOW)
            return
        rec = "да" if r.get("recognize_ok") else "нет"
        tr = r.get("sample_track", "—")
        messagebox.showinfo(
            "Тест",
            f"Сигнал: ок (уровень {r.get('level_2s', 0):.4f})\n"
            f"Распознано: {rec}\n"
            f"{tr}",
        )
        self.status_label.configure(text="Проверка завершена", fg=Theme.BRAND)

    def _undo_delete(self):
        snap = self._last_deleted_snapshot
        if not snap:
            messagebox.showinfo("Отмена", "Нечего восстанавливать.")
            return
        if self.recognizer.database.restore_track(snap):
            self._last_deleted_snapshot = None
            tid, info = self._track_row_to_info(
                (
                    snap["id"],
                    snap["title"],
                    snap["artist"],
                    snap["album"],
                    snap["spotify_url"],
                    snap["soundcloud_url"],
                    snap["youtube_music_url"],
                    snap["monochrome_url"],
                    snap.get("cover_art_url", ""),
                    snap["recognized_at"],
                )
            )
            self._add_track_card(
                info, is_new=False, track_id=tid, is_pending=False, force_display=True
            )
            self.status_label.configure(text="Трек восстановлен", fg=Theme.BRAND)
        else:
            messagebox.showerror("Отмена", "Не удалось восстановить (конфликт в базе).")

    def _apply_search(self):
        q = self.search_var.get().strip().lower()
        visible = [
            c for c in self.track_cards if (not q or q in getattr(c, "search_blob", ""))
        ]
        for c in self.track_cards:
            c.pack_forget()
        for c in visible:
            c.pack(fill="x", pady=(0, 10))
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass
        self._refresh_empty_state()

    def _refresh_empty_state(self):
        """Пустой список или нет совпадений поиска."""
        if not hasattr(self, "_empty_placeholder"):
            return
        q = self.search_var.get().strip().lower()
        visible = [
            c for c in self.track_cards if (not q or q in getattr(c, "search_blob", ""))
        ]
        if len(self.track_cards) == 0:
            self._empty_title.configure(text="Пока пусто")
            self._empty_sub.configure(
                text="Нажмите «Слушать» или «Один раз»"
            )
            self._empty_placeholder.pack(fill="x", pady=40)
        elif len(visible) == 0:
            self._empty_title.configure(text="Ничего не найдено")
            self._empty_sub.configure(text="Измените запрос в поле поиска")
            self._empty_placeholder.pack(fill="x", pady=40)
        else:
            self._empty_placeholder.pack_forget()
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass

    def _show_settings(self):
        """Окно настроек — прокрутка, секции, стиль как у главного окна."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Настройки")
        dialog.geometry("520x680")
        dialog.minsize(440, 480)
        dialog.configure(bg=Theme.BG_APP)
        dialog.transient(self.root)
        dialog.grab_set()

        aw = tk.Frame(dialog, bg=Theme.BG_APP, height=5)
        aw.pack(fill="x")
        aw.pack_propagate(False)
        tk.Frame(aw, bg=Theme.ACCENT, height=1).pack(fill="x")
        tk.Frame(aw, bg=Theme.ACCENT_LINE, height=3).pack(fill="x")
        tk.Frame(aw, bg=Theme.BG_APP, height=1).pack(fill="x")

        head = tk.Frame(dialog, bg=Theme.BG_APP)
        head.pack(fill="x", padx=24, pady=(16, 8))
        tk.Label(
            head,
            text="Параметры",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_HEAD,
        ).pack(anchor="w")
        tk.Label(
            head,
            text="Интервалы, API и интеграции",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(4, 0))

        scroll_outer = tk.Frame(dialog, bg=Theme.BG_APP)
        scroll_outer.pack(fill="both", expand=True, padx=24, pady=(0, 8))

        canvas = tk.Canvas(scroll_outer, bg=Theme.BG_APP, highlightthickness=0)
        sb = ttk.Scrollbar(scroll_outer, orient="vertical", command=canvas.yview)
        settings_frame = tk.Frame(canvas, bg=Theme.BG_APP)
        win_id = canvas.create_window((0, 0), window=settings_frame, anchor="nw")

        def _inner_cfg(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _canvas_cfg(e):
            canvas.itemconfigure(win_id, width=e.width)

        settings_frame.bind("<Configure>", _inner_cfg)
        canvas.bind("<Configure>", _canvas_cfg)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        canvas.bind(
            "<MouseWheel>",
            lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )

        def sec_title(text):
            tk.Label(
                settings_frame,
                text=text.upper(),
                bg=Theme.BG_APP,
                fg=Theme.TEXT_MUTED,
                font=Theme.FONT_TINY,
            ).pack(anchor="w", pady=(16, 6))

        def card():
            shell = tk.Frame(settings_frame, bg=Theme.BORDER, padx=1, pady=1)
            shell.pack(fill="x", pady=(0, 4))
            inner = tk.Frame(shell, bg=Theme.BG_SURFACE)
            inner.pack(fill="x")
            pad = tk.Frame(inner, bg=Theme.BG_SURFACE)
            pad.pack(fill="x", padx=14, pady=14)
            return pad

        def lbl(parent, t, first=False):
            tk.Label(
                parent,
                text=t,
                bg=Theme.BG_SURFACE,
                fg=Theme.TEXT_SECONDARY,
                font=Theme.FONT_SMALL,
            ).pack(anchor="w", pady=((0, 2) if first else (8, 2)))

        def entry_row(parent, var, show=None):
            e = tk.Entry(
                parent,
                textvariable=var,
                bg=Theme.BG_INPUT,
                fg=Theme.TEXT_PRIMARY,
                font=Theme.FONT_BODY,
                insertbackground=Theme.TEXT_PRIMARY,
                show=show,
                relief="flat",
                highlightthickness=1,
                highlightbackground=Theme.BORDER,
                highlightcolor=Theme.BORDER_FOCUS,
            )
            e.pack(anchor="w", fill="x")

        sec_title("Распознавание")
        c1 = card()
        interval_var = tk.StringVar(value=str(self.recognizer.RECOGNITION_INTERVAL))
        lbl(c1, "Интервал между попытками (сек, мин. 5):", first=True)
        entry_row(c1, interval_var)
        same_var = tk.StringVar(value=str(self.recognizer.INTERVAL_SAME_TRACK))
        lbl(c1, "Пауза при том же треке / стабильном звуке (сек):")
        entry_row(c1, same_var)

        sec_title("AudD")
        c2 = card()
        audd_var = tk.StringVar(value=str(self._load_setting("audd_token", "") or ""))
        lbl(c2, "API token (запас при промахе Shazam, docs.audd.io):", first=True)
        entry_row(c2, audd_var)
        audd_lim = tk.StringVar(value=str(self._load_setting("audd_daily_limit", 100)))
        lbl(c2, "Макс. запросов в сутки (0 = без лимита в коде):")
        entry_row(c2, audd_lim)

        sec_title("Last.fm")
        c3 = card()
        lfk = tk.StringVar(value=str(self._load_setting("lastfm_api_key", "") or ""))
        lbl(c3, "API key:", first=True)
        entry_row(c3, lfk)
        lfs = tk.StringVar(value=str(self._load_setting("lastfm_api_secret", "") or ""))
        lbl(c3, "API secret:")
        entry_row(c3, lfs, show="*")
        lfss = tk.StringVar(value=str(self._load_setting("lastfm_session_key", "") or ""))
        lbl(c3, "Session key (после авторизации API):")
        entry_row(c3, lfss)

        sec_title("Горячая клавиша")
        c4 = card()
        hotkey_en = tk.BooleanVar(value=bool(self._load_setting("hotkey_enabled", False)))
        tk.Checkbutton(
            c4,
            text="Глобальное сочетание «распознать» (перезапуск трея, pynput)",
            variable=hotkey_en,
            bg=Theme.BG_SURFACE,
            fg=Theme.TEXT_PRIMARY,
            selectcolor=Theme.BG_ELEVATED,
            activebackground=Theme.BG_SURFACE,
            activeforeground=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(0, 6))
        hotkey_var = tk.StringVar(value=str(self._load_setting("hotkey", "<ctrl>+<alt>+r")))
        lbl(c4, "Сочетание (пример: <ctrl>+<alt>+r):")
        entry_row(c4, hotkey_var)

        sec_title("Запуск Windows")
        c5 = card()
        autostart_var = tk.BooleanVar(value=self._check_autostart())
        tk.Checkbutton(
            c5,
            text="Автозапуск при включении Windows",
            variable=autostart_var,
            bg=Theme.BG_SURFACE,
            fg=Theme.TEXT_PRIMARY,
            selectcolor=Theme.BG_ELEVATED,
            activebackground=Theme.BG_SURFACE,
            activeforeground=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(0, 4))
        start_minimized_var = tk.BooleanVar(value=self._load_setting("start_minimized", False))
        tk.Checkbutton(
            c5,
            text="Запускать свёрнутым в трей",
            variable=start_minimized_var,
            bg=Theme.BG_SURFACE,
            fg=Theme.TEXT_PRIMARY,
            selectcolor=Theme.BG_ELEVATED,
            activebackground=Theme.BG_SURFACE,
            activeforeground=Theme.TEXT_PRIMARY,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(4, 0))

        btn_frame = tk.Frame(dialog, bg=Theme.BG_APP)
        btn_frame.pack(fill="x", padx=24, pady=(4, 16))

        def save_settings():
            try:
                interval = int(interval_var.get())
                if interval < 5:
                    interval = 5
                self._save_setting("interval", interval)
            except Exception:
                pass
            try:
                st = int(same_var.get())
                if st < 10:
                    st = 10
                self._save_setting("interval_same_track", st)
            except Exception:
                pass
            self._save_setting("audd_token", audd_var.get().strip())
            try:
                self._save_setting("audd_daily_limit", int(audd_lim.get()))
            except Exception:
                self._save_setting("audd_daily_limit", 100)
            self._save_setting("lastfm_api_key", lfk.get().strip())
            self._save_setting("lastfm_api_secret", lfs.get().strip())
            self._save_setting("lastfm_session_key", lfss.get().strip())
            self._save_setting("hotkey_enabled", hotkey_en.get())
            self._save_setting("hotkey", hotkey_var.get().strip() or "<ctrl>+<alt>+r")

            if autostart_var.get():
                self._enable_autostart()
            else:
                self._disable_autostart()
            self._save_setting("start_minimized", start_minimized_var.get())
            self.recognizer.reload_settings()
            dialog.destroy()

        save_btn = tk.Button(
            btn_frame,
            text="Сохранить",
            bg=Theme.BRAND,
            fg=Theme.TEXT_ON_LIGHT_BTN,
            font=Theme.FONT_BODY,
            relief="flat",
            padx=22,
            pady=8,
            cursor="hand2",
            activebackground=Theme.BRAND_DIM,
            command=save_settings,
        )
        save_btn.pack(side="right", padx=(8, 0))
        cancel_btn = tk.Button(
            btn_frame,
            text="Отмена",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_BODY,
            relief="flat",
            padx=22,
            pady=8,
            cursor="hand2",
            command=dialog.destroy,
        )
        cancel_btn.pack(side="right")
        _bind_flat_hover(cancel_btn, Theme.BG_ELEVATED, Theme.BG_HOVER)
        _bind_flat_hover(save_btn, Theme.BRAND, Theme.BRAND_DIM)
    
    def _show_stats(self):
        """Окно статистики — карточки и акцент как в основном UI."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Статистика")
        dialog.geometry("480x520")
        dialog.minsize(400, 420)
        dialog.configure(bg=Theme.BG_APP)
        dialog.transient(self.root)

        aw = tk.Frame(dialog, bg=Theme.BG_APP, height=5)
        aw.pack(fill="x")
        aw.pack_propagate(False)
        tk.Frame(aw, bg=Theme.ACCENT, height=1).pack(fill="x")
        tk.Frame(aw, bg=Theme.ACCENT_LINE, height=3).pack(fill="x")
        tk.Frame(aw, bg=Theme.BG_APP, height=1).pack(fill="x")

        head = tk.Frame(dialog, bg=Theme.BG_APP)
        head.pack(fill="x", padx=24, pady=(18, 12))
        tk.Label(
            head,
            text="Статистика",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_HEAD,
        ).pack(anchor="w")
        tk.Label(
            head,
            text="Сводка по базе распознанных треков",
            bg=Theme.BG_APP,
            fg=Theme.TEXT_MUTED,
            font=Theme.FONT_SMALL,
        ).pack(anchor="w", pady=(4, 0))

        stats = self._get_stats()

        shell = tk.Frame(dialog, bg=Theme.BORDER, padx=1, pady=1)
        shell.pack(fill="x", padx=24, pady=(0, 8))
        stats_frame = tk.Frame(shell, bg=Theme.BG_SURFACE)
        stats_frame.pack(fill="x")
        inner = tk.Frame(stats_frame, bg=Theme.BG_SURFACE)
        inner.pack(fill="x", padx=16, pady=16)

        stats_items = [
            ("Всего треков", str(stats["total"])),
            ("За сегодня", str(stats["today"])),
            ("За неделю", str(stats["week"])),
            ("Уникальных артистов", str(stats["artists"])),
        ]

        for i, (label, value) in enumerate(stats_items):
            row = tk.Frame(inner, bg=Theme.BG_SURFACE)
            row.pack(fill="x", pady=(0, 12 if i < len(stats_items) - 1 else 0))
            tk.Label(
                row,
                text=label,
                bg=Theme.BG_SURFACE,
                fg=Theme.TEXT_SECONDARY,
                font=Theme.FONT_BODY,
            ).pack(side="left")
            tk.Label(
                row,
                text=value,
                bg=Theme.BG_SURFACE,
                fg=Theme.ACCENT,
                font=Theme.FONT_HEAD,
            ).pack(side="right")

        if stats["top_artists"]:
            tk.Label(
                dialog,
                text="ТОП АРТИСТОВ",
                bg=Theme.BG_APP,
                fg=Theme.TEXT_MUTED,
                font=Theme.FONT_TINY,
            ).pack(anchor="w", padx=24, pady=(12, 6))

            tshell = tk.Frame(dialog, bg=Theme.BORDER, padx=1, pady=1)
            tshell.pack(fill="x", padx=24, pady=(0, 8))
            top_frame = tk.Frame(tshell, bg=Theme.BG_SURFACE)
            top_frame.pack(fill="x")
            tinner = tk.Frame(top_frame, bg=Theme.BG_SURFACE)
            tinner.pack(fill="x", padx=16, pady=12)

            for i, (artist, count) in enumerate(stats["top_artists"][:5], 1):
                row = tk.Frame(tinner, bg=Theme.BG_ELEVATED)
                row.pack(fill="x", pady=(0, 6))
                tk.Label(
                    row,
                    text=f"{i}.  {artist}",
                    bg=Theme.BG_ELEVATED,
                    fg=Theme.TEXT_PRIMARY,
                    font=Theme.FONT_SMALL,
                    anchor="w",
                ).pack(side="left", fill="x", expand=True, padx=10, pady=8)
                tk.Label(
                    row,
                    text=f"{count}",
                    bg=Theme.BG_ELEVATED,
                    fg=Theme.TEXT_MUTED,
                    font=Theme.FONT_SMALL,
                ).pack(side="right", padx=10, pady=8)

        bf = tk.Frame(dialog, bg=Theme.BG_APP)
        bf.pack(fill="x", padx=24, pady=(8, 16))
        close_btn = tk.Button(
            bf,
            text="Закрыть",
            bg=Theme.BG_ELEVATED,
            fg=Theme.TEXT_PRIMARY,
            font=Theme.FONT_BODY,
            relief="flat",
            padx=20,
            pady=8,
            cursor="hand2",
            command=dialog.destroy,
        )
        close_btn.pack(side="right")
        _bind_flat_hover(close_btn, Theme.BG_ELEVATED, Theme.BG_HOVER)
    
    def _get_stats(self):
        """Получает статистику из базы"""
        import sqlite3
        from datetime import datetime, timedelta
        
        stats = {'total': 0, 'today': 0, 'week': 0, 'artists': 0, 'top_artists': []}
        
        try:
            conn = sqlite3.connect(self.recognizer.database.db_path)
            cursor = conn.cursor()
            
            cursor.execute('SELECT COUNT(*) FROM tracks')
            stats['total'] = cursor.fetchone()[0]
            
            today = datetime.now().strftime('%Y-%m-%d')
            cursor.execute('SELECT COUNT(*) FROM tracks WHERE DATE(recognized_at) = ?', (today,))
            stats['today'] = cursor.fetchone()[0]
            
            week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
            cursor.execute('SELECT COUNT(*) FROM tracks WHERE DATE(recognized_at) >= ?', (week_ago,))
            stats['week'] = cursor.fetchone()[0]
            
            cursor.execute('SELECT COUNT(DISTINCT artist) FROM tracks')
            stats['artists'] = cursor.fetchone()[0]
            
            cursor.execute('''
                SELECT artist, COUNT(*) as cnt FROM tracks 
                GROUP BY artist ORDER BY cnt DESC LIMIT 5
            ''')
            stats['top_artists'] = cursor.fetchall()
            
            conn.close()
        except:
            pass
        
        return stats
    
    def _check_autostart(self):
        """Проверяет включен ли автозапуск"""
        import winreg
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
            winreg.QueryValueEx(key, "MusicRecognizer")
            winreg.CloseKey(key)
            return True
        except:
            return False
    
    def _enable_autostart(self):
        """Включает автозапуск"""
        import winreg
        import sys
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            
            script_path = os.path.abspath(__file__)
            python_path = sys.executable
            cmd = f'"{python_path}" "{script_path}"'
            
            winreg.SetValueEx(key, "MusicRecognizer", 0, winreg.REG_SZ, cmd)
            winreg.CloseKey(key)
        except Exception as e:
            print(f"Autostart error: {e}")
    
    def _disable_autostart(self):
        """Отключает автозапуск"""
        import winreg
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key, "MusicRecognizer")
            winreg.CloseKey(key)
        except:
            pass
    
    def _load_setting(self, name, default=None):
        """Загружает настройку из файла"""
        import json
        settings_file = os.path.join(os.path.dirname(__file__), "settings.json")
        try:
            if os.path.exists(settings_file):
                with open(settings_file, 'r') as f:
                    settings = json.load(f)
                    return settings.get(name, default)
        except:
            pass
        return default
    
    def _save_setting(self, name, value):
        """Сохраняет настройку в файл"""
        import json
        settings_file = os.path.join(os.path.dirname(__file__), "settings.json")
        try:
            settings = {}
            if os.path.exists(settings_file):
                with open(settings_file, 'r') as f:
                    settings = json.load(f)
            settings[name] = value
            with open(settings_file, 'w') as f:
                json.dump(settings, f)
        except:
            pass
    
    def _on_track_recognized(self, track_info, is_new, is_pending=False, clear_pending=False, track_id=None, **kwargs):
        """Вызывается из потока распознавания — только постановка в очередь в главном потоке Tk."""

        def _enqueue_on_main():
            if clear_pending:
                self._ui_queue.append(("clear_pending",))
                self._request_ui_flush()
                return
            # Дубликат в БД — не обновляем статус и не дергаем очередь (карточка всё равно не создаётся)
            if not is_new and not is_pending:
                return
            # track_id приходит из recognition loop (реальный id строки, не COUNT)
            self._ui_queue.append(
                ("add_track", track_info, is_new, track_id if is_new else None, is_pending)
            )
            self._request_ui_flush()

        self.root.after(0, _enqueue_on_main)

    def _request_ui_flush(self):
        """Слив очереди на ближайшем idle — без ожидания тика 100 ms (меньше «по одному кадру»)."""
        if self._ui_idle_pending:
            return
        self._ui_idle_pending = True
        self.root.after_idle(self._flush_ui_queue)

    def _flush_ui_queue(self):
        self._ui_idle_pending = False
        self._process_ui_queue_items()

    def _process_ui_queue_items(self):
        while self._ui_queue:
            item = self._ui_queue.pop(0)

            if item[0] == "add_track":
                track_info, is_new, track_id, is_pending = item[1], item[2], item[3], item[4]
                self._add_track_card(track_info, is_new, track_id, is_pending)
                t = track_info.get("title", "")[:28]
                if is_pending:
                    status = f"Ожидает: {t}"
                elif is_new:
                    status = f"Новый трек: {t}" + (f" · #{track_id}" if track_id else "")
                else:
                    status = t

                if is_pending:
                    color = Theme.ACCENT_YELLOW
                elif is_new:
                    color = Theme.BRAND
                else:
                    color = Theme.TEXT_SECONDARY
                self.status_label.configure(text=status, fg=color)

            elif item[0] == "status":
                self.status_label.configure(text=item[1], fg=item[2])

            elif item[0] == "clear_pending":
                for card in self.track_cards[:]:
                    if card.is_pending:
                        self.track_cards.remove(card)
                        card.destroy()
                        break
                self.status_label.configure(
                    text="Не подтверждено", fg=Theme.TEXT_SECONDARY
                )

    def _check_ui_queue(self):
        self._process_ui_queue_items()
        self.root.after(100, self._check_ui_queue)
    
    def _add_track_card(self, track_info, is_new=True, track_id=None, is_pending=False, force_display=False):
        track_key = compute_track_dedupe_key(
            track_info.get('title', ''),
            track_info.get('artist', ''),
        )

        # Уже есть карточка с этим id (без отдельного set — не рассинхронизируется int/str)
        tid = _normalize_track_id(track_id)
        if tid is not None and not is_pending:
            if any(
                _normalize_track_id(getattr(c, "track_id", None)) == tid
                for c in self.track_cards
            ):
                return

        if tid is not None:
            track_id = tid

        # Для pending - не показывать если трек уже подтверждён (в т.ч. вручную)
        if is_pending:
            if self.recognizer.last_confirmed_track == track_key:
                return  # Тот же трек уже подтверждён, не создаём pending
            for card in self.track_cards[:]:
                if card.is_pending:
                    old_key = compute_track_dedupe_key(
                        card.track_info.get('title', ''),
                        card.track_info.get('artist', ''),
                    )
                    if old_key != track_key:
                        self.track_cards.remove(card)
                        card.destroy()
                    else:
                        return  # Тот же pending, не добавляем дубликат
                    break
        
        # Подтверждённый трек - обновляем pending карточку если есть
        elif is_new:
            for card in self.track_cards[:]:
                if card.is_pending:
                    old_key = compute_track_dedupe_key(
                        card.track_info.get('title', ''),
                        card.track_info.get('artist', ''),
                    )
                    if old_key == track_key:
                        # Удаляем pending, создадим новую подтверждённую
                        self.track_cards.remove(card)
                        card.destroy()
                        break
        
        # Не показываем дубликаты (не новые и не pending)
        elif not is_new and not is_pending and not force_display:
            return
        
        card = TrackCard(
            self.tracks_frame, track_info, is_new, track_id,
            on_delete=self._on_track_delete if not is_pending else None,
            on_dismiss=self._on_pending_dismiss if is_pending else None,
            on_confirm=self._on_pending_confirm if is_pending else None,
            is_pending=is_pending
        )
        
        # Новые треки сверху
        if self.track_cards:
            card.pack(fill='x', pady=(0, 10), before=self.track_cards[0])
        else:
            card.pack(fill='x', pady=(0, 10))
        
        self.track_cards.insert(0, card)

        if len(self.track_cards) > 50:
            # Удаляем по минимальному id, а не «последний в списке» — порядок мог быть неверным до reorder
            candidates = []
            for i, c in enumerate(self.track_cards):
                if getattr(c, "is_pending", False):
                    continue
                tid = _normalize_track_id(getattr(c, "track_id", None))
                if tid is not None:
                    candidates.append((i, tid))
            if candidates:
                victim_i = min(candidates, key=lambda x: x[1])[0]
            else:
                victim_i = len(self.track_cards) - 1
            old_card = self.track_cards.pop(victim_i)
            old_card.destroy()

        self._update_count()
        self.canvas.yview_moveto(0)
        self._apply_search()

    def _on_pending_dismiss(self, card):
        """Сброс pending — убираем карточку, очищаем pending в recognizer"""
        self.recognizer.clear_pending()
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()
        self._update_count()
        self._apply_search()

    def _on_pending_confirm(self, card):
        """Ручное подтверждение — добавляем трек в базу, запоминаем чтобы не показывать pending снова"""
        track_info = card.track_info
        self.recognizer.force_confirm_track(track_info)
        is_new, track_id = self.recognizer.database.add_track(track_info)
        if is_new:
            self.recognizer.reload_settings()
            try_lastfm_scrobble(track_info, self.recognizer._settings)
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()
        self._add_track_card(track_info, is_new=is_new, track_id=track_id, is_pending=False)
        self.status_label.configure(
            text=f"Добавлено: {track_info.get('artist', '')} – {track_info.get('title', '')[:30]}",
            fg=Theme.BRAND,
        )
    
    def _on_track_delete(self, card):
        """Удаление трека из базы и интерфейса"""
        track_info = card.track_info
        title = track_info.get('title', '')
        artist = track_info.get('artist', '')
        
        ok, snap = self.recognizer.database.delete_track(title, artist)
        if ok and snap:
            self._last_deleted_snapshot = snap
        
        # Удаляем из интерфейса
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()

        self._update_count()
        self.status_label.configure(
            text=f"Удалено: {title[:20]}...",
            fg=Theme.TEXT_SECONDARY
        )
        self._apply_search()

    def _update_count(self):
        total = self.recognizer.database.get_track_count()
        self.count_label.configure(text=f"{total} треков в базе")
        self._refresh_empty_state()
    
    def run(self):
        def on_closing():
            if self.recognizer.is_running:
                self.recognizer.stop()
            try:
                self.recognizer.audio_capture.close()
            except:
                pass
            self.root.destroy()
        
        self.root.protocol("WM_DELETE_WINDOW", on_closing)
        self.root.mainloop()


def main():
    if not _ensure_single_gui_instance():
        return
    app = MusicRecognizerApp()
    app.run()


if __name__ == "__main__":
    main()
