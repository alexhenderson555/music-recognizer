#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🎵 Music Recognizer - версия с системным треем
Работает в фоне и показывает уведомления при распознавании треков
"""

import os
import sys
import threading
import webbrowser
import atexit
import ctypes
import subprocess
import json
import logging
import time
from datetime import datetime
from urllib.parse import quote

# Ранний файловый lock, чтобы не поднимать второй трей-инстанс.
if os.name == "nt":
    try:
        import tempfile
        import msvcrt
        _lock_path = os.path.join(tempfile.gettempdir(), "music_recognizer_tray.lock")
        _lock_file = open(_lock_path, "w")
        msvcrt.locking(_lock_file.fileno(), msvcrt.LK_NBLCK, 1)
    except Exception:
        sys.exit(0)

# Добавляем путь для импорта
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import pystray
    from pystray import MenuItem as item
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False
    print("⚠️ Для работы системного трея установите: pip install pystray pillow")

try:
    from win10toast_click import ToastNotifier
    TOAST_AVAILABLE = True
except ImportError:
    try:
        from win10toast import ToastNotifier
        TOAST_AVAILABLE = True
    except ImportError:
        TOAST_AVAILABLE = False
        print("⚠️ Для уведомлений установите: pip install win10toast-click")

from music_recognizer import (
    MusicRecognizer,
    AudioCapture,
    compute_track_dedupe_key,
    try_lastfm_scrobble,
    ensure_settings_file_exists,
)

ensure_settings_file_exists()

RUNTIME_STATE_FILE = os.path.join(os.path.dirname(__file__), "runtime_state.json")
logger = logging.getLogger(__name__)


def _ensure_single_instance():
    """Гарантирует один инстанс трея через Windows mutex."""
    if os.name != "nt":
        return True

    kernel32 = ctypes.windll.kernel32
    mutex_name = "Global\\MusicRecognizerTraySingleton"
    mutex = kernel32.CreateMutexW(None, False, mutex_name)
    already_exists = kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS

    if already_exists:
        return False

    def _cleanup():
        try:
            kernel32.ReleaseMutex(mutex)
        except Exception:
            pass
        try:
            kernel32.CloseHandle(mutex)
        except Exception:
            pass

    atexit.register(_cleanup)
    return True


class TrayMusicRecognizer:
    """Music Recognizer с системным треем"""
    NOTIFY_COOLDOWN_SECONDS = 300  # 5 минут на один и тот же трек
    SILENCE_WATCHDOG_SECONDS = 120
    SILENCE_WATCHDOG_INTERVAL_SECONDS = 20
    PROBE_AUDIO_THRESHOLD = 0.02
    
    def __init__(self):
        self.recognizer = MusicRecognizer(callback=self._on_track_recognized)
        self.icon = None
        self.toaster = ToastNotifier() if TOAST_AVAILABLE else None
        self.last_track = None
        self.is_paused = False
        self._last_notification_by_track = {}
        self._restart_requested = False
        self._watchdog_stop = threading.Event()
        self._watchdog_thread = None
        self._write_runtime_state(False)

    @staticmethod
    def _build_monochrome_url(track_info):
        artist = track_info.get('artist', '').strip()
        title = track_info.get('title', '').strip()
        query = f"{artist} {title}".strip()
        if not query:
            return ""
        return f"https://monochrome.tf/search/{quote(query)}"

    @staticmethod
    def _build_youtube_music_url(track_info):
        artist = track_info.get('artist', '').strip()
        title = track_info.get('title', '').strip()
        query = f"{artist} {title}".strip()
        if not query:
            return ""
        return f"https://music.youtube.com/search?q={quote(query)}"

    def _should_send_notification(self, track_info):
        track_key = compute_track_dedupe_key(
            track_info.get('title', ''),
            track_info.get('artist', ''),
        )
        if not track_key or track_key == "::":
            return True
        now = time.time()
        last_sent = self._last_notification_by_track.get(track_key, 0)
        if now - last_sent < self.NOTIFY_COOLDOWN_SECONDS:
            return False
        self._last_notification_by_track[track_key] = now
        return True

    def _probe_audio_level(self):
        """Пробный захват в отдельном AudioCapture для проверки реального сигнала."""
        try:
            probe = AudioCapture()
            data = probe.capture_audio(duration_seconds=2)
            level = float(abs(data).mean())
            probe.close()
            return level
        except Exception:
            return 0.0

    def _spawn_replacement_tray(self):
        """Запускает новый tray-процесс с небольшой задержкой."""
        base_dir = os.path.dirname(__file__)
        venv_pythonw = os.path.join(base_dir, "venv", "Scripts", "pythonw.exe")
        python_exe = venv_pythonw if os.path.exists(venv_pythonw) else sys.executable
        cmd = (
            f"Start-Sleep -Seconds 2; "
            f"Start-Process -FilePath '{python_exe}' "
            f"-ArgumentList 'tray_app.py' "
            f"-WorkingDirectory '{base_dir}'"
        )
        subprocess.Popen(["powershell", "-NoProfile", "-Command", cmd], cwd=base_dir)

    def _watchdog_loop(self):
        """Следит за длительной ложной тишиной и самовосстанавливает tray."""
        while not self._watchdog_stop.is_set():
            self._watchdog_stop.wait(self.SILENCE_WATCHDOG_INTERVAL_SECONDS)
            if self._watchdog_stop.is_set():
                break
            if not self.recognizer.is_running or self.is_paused or self._restart_requested:
                continue

            last_non_silent_ts = getattr(self.recognizer, "last_non_silent_ts", time.time())
            silence_for = time.time() - float(last_non_silent_ts)
            if silence_for < self.SILENCE_WATCHDOG_SECONDS:
                continue

            probe_level = self._probe_audio_level()
            if probe_level <= self.PROBE_AUDIO_THRESHOLD:
                logger.info("Watchdog: no real signal detected (probe=%.4f), skip restart", probe_level)
                continue

            logger.warning(
                "Watchdog: recognizer stuck in silence (%.0fs), probe=%.4f -> restarting tray",
                silence_for,
                probe_level,
            )
            self._restart_requested = True
            self._spawn_replacement_tray()
            try:
                self.recognizer.stop()
            except Exception:
                pass
            self._write_runtime_state(False)
            if self.icon:
                self.icon.stop()
            break

    def _write_runtime_state(self, running):
        """Пишет текущее состояние трея для GUI."""
        state = {
            "tray_running": bool(running),
            "pid": os.getpid(),
            "updated_at": datetime.now().isoformat(timespec="seconds")
        }
        try:
            with open(RUNTIME_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f)
        except Exception:
            pass
    
    def _create_icon_image(self, color="green"):
        """Создает иконку для трея"""
        # Создаем простую иконку с нотой
        size = 64
        image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        
        # Цвет в зависимости от состояния
        colors = {
            "green": "#3fb950",
            "red": "#f85149", 
            "gray": "#8b949e",
            "blue": "#58a6ff"
        }
        fill_color = colors.get(color, colors["gray"])
        
        # Рисуем круг
        draw.ellipse([4, 4, size-4, size-4], fill=fill_color)
        
        # Рисуем ноту (символ музыки)
        draw.ellipse([16, 36, 30, 50], fill="white")
        draw.rectangle([28, 14, 32, 40], fill="white")
        draw.ellipse([34, 36, 48, 50], fill="white")
        draw.rectangle([46, 14, 50, 40], fill="white")
        draw.rectangle([28, 10, 50, 18], fill="white")
        
        return image
    
    def _on_track_recognized(self, track_info, is_new, is_pending=False, clear_pending=False, **kwargs):
        """Callback при распознавании трека"""
        if clear_pending or not track_info:
            return

        if is_pending:
            # Для трея не шумим pending-событиями, ждём подтверждения трека.
            return

        self.last_track = track_info
        
        title = track_info.get('title', 'Unknown')
        artist = track_info.get('artist', 'Unknown')
        
        print(f"{'🆕' if is_new else '🔄'} {artist} - {title}")
        
        # Показываем уведомление только для новой записи в БД;
        # дубликаты — в лог, без тоста.
        # Ограничение: не чаще раза в 5 минут на один трек.
        if self.toaster and is_new and self._should_send_notification(track_info):
            try:
                # По клику открываем оба поиска: YouTube Music + Monochrome.
                youtube_url = (
                    track_info.get('youtube_music_url', '')
                    or self._build_youtube_music_url(track_info)
                )
                monochrome_url = (
                    track_info.get('monochrome_url', '')
                    or self._build_monochrome_url(track_info)
                )
                fallback_url = track_info.get('spotify_url', '')
                
                def on_click():
                    if monochrome_url:
                        webbrowser.open(monochrome_url)
                    if youtube_url:
                        webbrowser.open_new_tab(youtube_url)
                    if (not youtube_url) and (not monochrome_url) and fallback_url:
                        webbrowser.open(fallback_url)
                
                self.toaster.show_toast(
                    "🎵 Распознан трек",
                    f"{artist}\n{title}",
                    duration=5,
                    threaded=True,
                    callback_on_click=on_click if hasattr(self.toaster, 'show_toast') and (youtube_url or monochrome_url or fallback_url) else None
                )
            except Exception as e:
                logger.exception("Clickable notification failed")
                # Fallback: отправляем обычный тост без callback, чтобы не терять уведомление.
                try:
                    self.toaster.show_toast(
                        "🎵 Распознан трек",
                        f"{artist}\n{title}",
                        duration=5,
                        threaded=True
                    )
                except Exception:
                    logger.exception("Fallback notification also failed")
        
        # Обновляем иконку
        if self.icon and is_new:
            self.icon.icon = self._create_icon_image("blue")
            # Через 2 секунды возвращаем зеленую
            threading.Timer(2.0, lambda: self._update_icon("green")).start()
    
    def _update_icon(self, color):
        """Обновляет иконку"""
        if self.icon:
            self.icon.icon = self._create_icon_image(color)
    
    def _toggle_recognition(self, icon, item):
        """Переключает распознавание"""
        if self.recognizer.is_running:
            self.recognizer.stop()
            self.is_paused = True
            self._write_runtime_state(False)
            self._update_icon("gray")
            print("⏸️ Распознавание приостановлено")
        else:
            self.recognizer.start()
            self.is_paused = False
            self._write_runtime_state(True)
            self._update_icon("green")
            print("▶️ Распознавание возобновлено")
    
    def _recognize_now(self, icon, item):
        """Однократное распознавание"""
        print("🎤 Захват аудио...")
        self._update_icon("blue")
        
        def do_recognize():
            result = self.recognizer.recognize_once()
            if result:
                is_new, _ = self.recognizer.database.add_track(result)
                if is_new:
                    self.recognizer.reload_settings()
                    try_lastfm_scrobble(result, self.recognizer._settings)
                self._on_track_recognized(result, is_new=is_new)
            else:
                print("❌ Трек не распознан")
                self._update_icon("red")
                threading.Timer(2.0, lambda: self._update_icon(
                    "green" if self.recognizer.is_running else "gray"
                )).start()
        
        threading.Thread(target=do_recognize, daemon=True).start()
    
    def _show_last_track(self, icon, item):
        """Показывает последний распознанный трек"""
        if self.last_track:
            url = (
                self.last_track.get('monochrome_url', '')
                or self._build_monochrome_url(self.last_track)
                or self.last_track.get('spotify_url', '')
                or self.last_track.get('youtube_music_url', '')
                or self.last_track.get('apple_music_url', '')
            )
            if url:
                webbrowser.open(url)
            else:
                print(f"Последний трек: {self.last_track.get('artist')} - {self.last_track.get('title')}")
        else:
            print("Ещё ни один трек не был распознан")
    
    def _open_history(self, icon, item):
        """Открывает историю треков (Excel)"""
        filename = os.path.abspath(self.recognizer.database.EXCEL_FILE)
        if os.path.exists(filename):
            os.startfile(filename)
            print(f"📂 Открыт: {filename}")
        else:
            print("История пока пуста")
    
    def _open_gui(self, icon, item):
        """Открывает GUI приложение"""
        gui_path = os.path.join(os.path.dirname(__file__), "gui_app.py")
        venv_pythonw = os.path.join(os.path.dirname(__file__), "venv", "Scripts", "pythonw.exe")
        python_exe = venv_pythonw if os.path.exists(venv_pythonw) else sys.executable
        try:
            subprocess.Popen([python_exe, gui_path], cwd=os.path.dirname(__file__))
            print("🖥️ GUI открыт")
        except Exception as e:
            print(f"Ошибка запуска GUI: {e}")
    
    def _quit(self, icon, item):
        """Выход из приложения"""
        print("👋 Завершение работы...")
        self._watchdog_stop.set()
        self.recognizer.stop()
        self._write_runtime_state(False)
        icon.stop()
    
    def _get_status_text(self):
        """Возвращает текст статуса"""
        if self.recognizer.is_running:
            return "🔴 Слушаю..."
        return "⏸️ Приостановлено"
    
    def run(self):
        """Запускает приложение"""
        if not TRAY_AVAILABLE:
            print("❌ Системный трей недоступен!")
            print("Запустите gui_app.py или music_recognizer.py вместо этого")
            return
        
        # Создаем меню
        menu = pystray.Menu(
            item(
                lambda text: self._get_status_text(),
                None,
                enabled=False
            ),
            item('─────────────', None, enabled=False),
            item(
                lambda text: '⏸️ Приостановить' if self.recognizer.is_running else '▶️ Продолжить',
                self._toggle_recognition
            ),
            item('🎤 Распознать сейчас', self._recognize_now),
            item('─────────────', None, enabled=False),
            item('🔗 Открыть последний трек', self._show_last_track),
            item('📋 История (Excel)', self._open_history),
            item('🖥️ Открыть GUI', self._open_gui),
            item('─────────────', None, enabled=False),
            item('❌ Выход', self._quit)
        )
        
        # Создаем иконку
        self.icon = pystray.Icon(
            "music_recognizer",
            self._create_icon_image("green"),
            "Music Recognizer",
            menu
        )
        
        # Запускаем распознавание
        print("🎵 Music Recognizer запущен в системном трее!")
        print("   Кликните на иконку для управления")
        self.recognizer.start()
        self._write_runtime_state(True)
        self._watchdog_stop.clear()
        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self._watchdog_thread.start()

        self._start_hotkey_listener()

        # Запускаем трей
        self.icon.run()

    def _start_hotkey_listener(self):
        """Глобальная горячая клавиша «распознать сейчас» (pynput, опционально)."""
        base = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(base, "settings.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            return
        if not s.get("hotkey_enabled"):
            return
        try:
            from pynput.keyboard import GlobalHotKeys
        except ImportError:
            logger.warning("pynput not installed — hotkey disabled (pip install pynput)")
            return
        combo = (s.get("hotkey") or "<ctrl>+<alt>+r").strip()

        def on_hotkey():
            try:
                self._recognize_now(None, None)
            except Exception as e:
                logger.warning("Hotkey handler: %s", e)

        def run_hotkeys():
            try:
                with GlobalHotKeys({combo: on_hotkey}) as h:
                    h.join()
            except Exception as e:
                logger.warning("GlobalHotKeys failed: %s", e)

        threading.Thread(target=run_hotkeys, daemon=True).start()
        logger.info("Global hotkey enabled: %s", combo)


def main():
    if not _ensure_single_instance():
        return
    app = TrayMusicRecognizer()
    app.run()


if __name__ == "__main__":
    main()
