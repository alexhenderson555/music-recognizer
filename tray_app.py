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
from datetime import datetime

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

from music_recognizer import MusicRecognizer


class TrayMusicRecognizer:
    """Music Recognizer с системным треем"""
    
    def __init__(self):
        self.recognizer = MusicRecognizer(callback=self._on_track_recognized)
        self.icon = None
        self.toaster = ToastNotifier() if TOAST_AVAILABLE else None
        self.last_track = None
        self.is_paused = False
    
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
    
    def _on_track_recognized(self, track_info, is_new):
        """Callback при распознавании трека"""
        self.last_track = track_info
        
        title = track_info.get('title', 'Unknown')
        artist = track_info.get('artist', 'Unknown')
        
        print(f"{'🆕' if is_new else '🔄'} {artist} - {title}")
        
        # Показываем уведомление только для новых треков
        if is_new and self.toaster:
            try:
                # Сохраняем URL для клика (предпочитаем Spotify)
                url = track_info.get('spotify_url', '') or track_info.get('youtube_url', '')
                
                def on_click():
                    if url:
                        webbrowser.open(url)
                
                self.toaster.show_toast(
                    "🎵 Распознан трек",
                    f"{artist}\n{title}",
                    duration=5,
                    threaded=True,
                    callback_on_click=on_click if hasattr(self.toaster, 'show_toast') and url else None
                )
            except Exception as e:
                print(f"Ошибка уведомления: {e}")
        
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
            self._update_icon("gray")
            print("⏸️ Распознавание приостановлено")
        else:
            self.recognizer.start()
            self.is_paused = False
            self._update_icon("green")
            print("▶️ Распознавание возобновлено")
    
    def _recognize_now(self, icon, item):
        """Однократное распознавание"""
        print("🎤 Захват аудио...")
        self._update_icon("blue")
        
        def do_recognize():
            result = self.recognizer.recognize_once()
            if result:
                self.recognizer.database.add_track(result)
                self._on_track_recognized(result, is_new=True)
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
            url = (self.last_track.get('spotify_url', '') or 
                   self.last_track.get('youtube_url', '') or
                   self.last_track.get('apple_music_url', ''))
            if url:
                webbrowser.open(url)
            else:
                print(f"Последний трек: {self.last_track.get('artist')} - {self.last_track.get('title')}")
        else:
            print("Ещё ни один трек не был распознан")
    
    def _open_history(self, icon, item):
        """Открывает историю (экспорт CSV)"""
        filename = self.recognizer.database.export_to_csv()
        os.startfile(filename)
        print(f"📂 Открыт: {filename}")
    
    def _open_gui(self, icon, item):
        """Открывает GUI приложение"""
        gui_path = os.path.join(os.path.dirname(__file__), "gui_app.py")
        os.system(f'start python "{gui_path}"')
    
    def _quit(self, icon, item):
        """Выход из приложения"""
        print("👋 Завершение работы...")
        self.recognizer.stop()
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
            item('📋 История (CSV)', self._open_history),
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
        
        # Запускаем трей
        self.icon.run()


def main():
    app = TrayMusicRecognizer()
    app.run()


if __name__ == "__main__":
    main()
