#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🎵 Music Recognizer GUI - красивый интерфейс для распознавания музыки
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import webbrowser
from datetime import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from music_recognizer import MusicRecognizer


class ModernStyle:
    """Современная цветовая схема"""
    BG_DARK = "#0d1117"
    BG_CARD = "#161b22"
    BG_HOVER = "#21262d"
    ACCENT = "#58a6ff"
    ACCENT_GREEN = "#3fb950"
    ACCENT_RED = "#f85149"
    ACCENT_YELLOW = "#d29922"
    ACCENT_PURPLE = "#a371f7"
    ACCENT_ORANGE = "#FF5500"  # SoundCloud
    TEXT_PRIMARY = "#f0f6fc"
    TEXT_SECONDARY = "#8b949e"
    BORDER = "#30363d"


class TrackCard(tk.Frame):
    """Карточка распознанного трека"""
    
    def __init__(self, parent, track_info, is_new=False, track_id=None, on_delete=None, on_dismiss=None, on_confirm=None, is_pending=False, **kwargs):
        super().__init__(parent, bg=ModernStyle.BG_CARD, **kwargs)
        
        self.track_info = track_info
        self.track_id = track_id
        self.on_delete = on_delete
        self.on_dismiss = on_dismiss
        self.on_confirm = on_confirm
        self.is_pending = is_pending
        
        # Жёлтая рамка для pending
        border_color = ModernStyle.ACCENT_YELLOW if is_pending else ModernStyle.BORDER
        self.configure(highlightbackground=border_color, highlightthickness=2 if is_pending else 1)
        
        inner = tk.Frame(self, bg=ModernStyle.BG_CARD)
        inner.pack(fill='x', padx=15, pady=12)
        
        # Верхняя строка: статус + время + крестик
        top_frame = tk.Frame(inner, bg=ModernStyle.BG_CARD)
        top_frame.pack(fill='x')
        
        if is_pending:
            status = tk.Label(
                top_frame, text="⏳ ожидает подтверждения...", bg=ModernStyle.BG_CARD, 
                fg=ModernStyle.ACCENT_YELLOW, font=("Segoe UI", 9, "bold")
            )
        elif is_new:
            status_text = f"✓ #{track_id}" if track_id else "✓ НОВЫЙ"
            status = tk.Label(
                top_frame, text=status_text, bg=ModernStyle.BG_CARD, 
                fg=ModernStyle.ACCENT_GREEN, font=("Segoe UI", 9, "bold")
            )
        else:
            status = tk.Label(
                top_frame, text="○ уже в списке", bg=ModernStyle.BG_CARD, 
                fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 9)
            )
        status.pack(side='left')
        
        # Кнопка «Подтвердить» для pending
        if is_pending and on_confirm:
            confirm_btn = tk.Label(
                top_frame, text="✓ Подтвердить", bg=ModernStyle.ACCENT_GREEN, fg=ModernStyle.BG_DARK,
                font=("Segoe UI", 9, "bold"), padx=10, pady=2, cursor="hand2"
            )
            confirm_btn.pack(side='right', padx=(0, 8))
            confirm_btn.bind('<Button-1>', lambda e: on_confirm(self))
            confirm_btn.bind('<Enter>', lambda e: confirm_btn.configure(bg="#2ea043"))
            confirm_btn.bind('<Leave>', lambda e: confirm_btn.configure(bg=ModernStyle.ACCENT_GREEN))
        
        # Кнопка удаления (крестик)
        delete_btn = tk.Label(
            top_frame, text="✕", bg=ModernStyle.BG_CARD, 
            fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 12),
            cursor="hand2", padx=5
        )
        delete_btn.pack(side='right')
        delete_btn.bind('<Button-1>', self._on_delete_click)
        delete_btn.bind('<Enter>', lambda e: delete_btn.configure(fg=ModernStyle.ACCENT_RED))
        delete_btn.bind('<Leave>', lambda e: delete_btn.configure(fg=ModernStyle.TEXT_SECONDARY))
        
        time_label = tk.Label(
            top_frame, text=datetime.now().strftime("%H:%M:%S"),
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 9)
        )
        time_label.pack(side='right', padx=(0, 10))
        
        # Название трека
        title = tk.Label(
            inner, text=track_info.get('title', 'Unknown'),
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI Semibold", 14), anchor='w'
        )
        title.pack(fill='x', pady=(8, 2))
        
        # Исполнитель
        artist = tk.Label(
            inner, text=track_info.get('artist', 'Unknown'),
            bg=ModernStyle.BG_CARD, fg=ModernStyle.ACCENT,
            font=("Segoe UI", 12), anchor='w'
        )
        artist.pack(fill='x')
        
        # Кнопки ссылок
        links_frame = tk.Frame(inner, bg=ModernStyle.BG_CARD)
        links_frame.pack(fill='x', pady=(10, 0))
        
        if track_info.get('spotify_url'):
            self._create_link_button(links_frame, "🎵 Spotify", track_info['spotify_url'], "#1DB954")
        
        if track_info.get('soundcloud_url'):
            self._create_link_button(links_frame, "☁️ SoundCloud", track_info['soundcloud_url'], "#FF5500")
        
        if track_info.get('youtube_music_url'):
            self._create_link_button(links_frame, "▶️ YouTube Music", track_info['youtube_music_url'], "#FF0000")
    
    def _create_link_button(self, parent, text, url, hover_color=None):
        hover_color = hover_color or ModernStyle.ACCENT
        btn = tk.Label(
            parent, text=text, bg=ModernStyle.BG_HOVER, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI", 9), padx=10, pady=4, cursor="hand2"
        )
        btn.pack(side='left', padx=(0, 8))
        btn.bind('<Button-1>', lambda e: webbrowser.open(url))
        btn.bind('<Enter>', lambda e: btn.configure(bg=hover_color))
        btn.bind('<Leave>', lambda e: btn.configure(bg=ModernStyle.BG_HOVER))
    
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
        self.root.geometry("550x750")
        self.root.configure(bg=ModernStyle.BG_DARK)
        self.root.resizable(True, True)
        
        self.recognizer = MusicRecognizer(callback=self._on_track_recognized)
        self.track_cards = []
        self.last_track_id = None

        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TCombobox',
            fieldbackground=ModernStyle.BG_CARD,
            background=ModernStyle.BG_HOVER,
            foreground=ModernStyle.TEXT_PRIMARY,
            arrowcolor=ModernStyle.TEXT_PRIMARY,
            bordercolor=ModernStyle.BORDER,
            selectbackground=ModernStyle.BG_HOVER,
            selectforeground=ModernStyle.TEXT_PRIMARY,
        )
        
        # Загружаем настройки
        saved_interval = self._load_setting('interval', 20)
        self.recognizer.RECOGNITION_INTERVAL = saved_interval

        saved_device = self._load_setting('loopback_device', None)
        if saved_device:
            self.recognizer.audio_capture.set_loopback_device(saved_device)
        
        self._create_ui()
        self._ui_queue = []
        self._check_ui_queue()
    
    def _create_ui(self):
        """Создает интерфейс"""
        
        # Заголовок — статус на отдельной строке, чтобы длинный текст помещался
        header = tk.Frame(self.root, bg=ModernStyle.BG_CARD, height=64)
        header.pack(fill='x')
        header.pack_propagate(False)
        
        header_inner = tk.Frame(header, bg=ModernStyle.BG_CARD)
        header_inner.pack(expand=True, fill='both', padx=20, pady=6)
        
        title = tk.Label(
            header_inner, text="🎵 Music Recognizer",
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI Semibold", 16)
        )
        title.pack(anchor='w')
        
        self.status_label = tk.Label(
            header_inner, text="⏹ Остановлено",
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_SECONDARY,
            font=("Segoe UI", 10)
        )
        self.status_label.pack(anchor='w', fill='x')
        
        # Выбор loopback-устройства
        device_frame = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        device_frame.pack(fill='x', padx=20, pady=(6, 0))

        tk.Label(
            device_frame, text="🔊", bg=ModernStyle.BG_DARK,
            fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 12)
        ).pack(side='left')

        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(
            device_frame, textvariable=self.device_var,
            state='readonly', font=("Segoe UI", 10), width=45
        )
        self.device_combo.pack(side='left', padx=(6, 0), fill='x', expand=True)
        self.device_combo.bind('<<ComboboxSelected>>', self._on_device_changed)

        self._refresh_device_list()

        refresh_btn = tk.Button(
            device_frame, text="↻", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 11),
            relief='flat', padx=6, pady=0, cursor="hand2",
            command=self._refresh_device_list
        )
        refresh_btn.pack(side='left', padx=(4, 0))

        # Панель управления
        controls = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        controls.pack(fill='x', padx=20, pady=(8, 12))
        
        self.toggle_btn = tk.Button(
            controls, text="▶ ЗАПУСТИТЬ", bg=ModernStyle.ACCENT_GREEN,
            fg=ModernStyle.BG_DARK, font=("Segoe UI Semibold", 12),
            relief='flat', padx=20, pady=10, cursor="hand2",
            command=self._toggle_recognition
        )
        self.toggle_btn.pack(side='left')
        
        recognize_once_btn = tk.Button(
            controls, text="Распознать", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 11),
            relief='flat', padx=15, pady=10, cursor="hand2",
            command=self._recognize_once
        )
        recognize_once_btn.pack(side='left', padx=(10, 0))
        
        # Кнопка открытия Excel (иконка)
        excel_btn = tk.Button(
            controls, text="📊", bg=ModernStyle.ACCENT_GREEN,
            fg=ModernStyle.BG_DARK, font=("Segoe UI", 14),
            relief='flat', padx=10, pady=6, cursor="hand2",
            command=self._open_excel
        )
        excel_btn.pack(side='right')
        
        # Кнопка статистики (иконка)
        stats_btn = tk.Button(
            controls, text="📈", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 14),
            relief='flat', padx=8, pady=6, cursor="hand2",
            command=self._show_stats
        )
        stats_btn.pack(side='right', padx=(0, 5))
        
        # Кнопка настроек (иконка)
        settings_btn = tk.Button(
            controls, text="⚙", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 14),
            relief='flat', padx=8, pady=6, cursor="hand2",
            command=self._show_settings
        )
        settings_btn.pack(side='right', padx=(0, 5))
        
        # Разделитель
        separator = tk.Frame(self.root, bg=ModernStyle.BORDER, height=1)
        separator.pack(fill='x', padx=20)
        
        # Заголовок списка
        list_header = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        list_header.pack(fill='x', padx=20, pady=(10, 8))
        
        tk.Label(
            list_header, text="📋 Уникальные треки (новые сверху)",
            bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_SECONDARY,
            font=("Segoe UI", 10)
        ).pack(side='left')
        
        self.count_label = tk.Label(
            list_header, text="0 треков",
            bg=ModernStyle.BG_DARK, fg=ModernStyle.ACCENT_GREEN,
            font=("Segoe UI Semibold", 10)
        )
        self.count_label.pack(side='right')
        
        # Скроллируемый контейнер
        self.tracks_container = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        self.tracks_container.pack(fill='both', expand=True, padx=20, pady=(0, 20))
        
        self.canvas = tk.Canvas(
            self.tracks_container, bg=ModernStyle.BG_DARK, highlightthickness=0
        )
        scrollbar = ttk.Scrollbar(
            self.tracks_container, orient="vertical", command=self.canvas.yview
        )
        
        self.tracks_frame = tk.Frame(self.canvas, bg=ModernStyle.BG_DARK)
        
        self.tracks_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        
        self.canvas.create_window((0, 0), window=self.tracks_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        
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
            text=f"🔊 Loopback: {current}", fg=ModernStyle.ACCENT
        )

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
    
    def _toggle_recognition(self):
        if self.recognizer.is_running:
            self.toggle_btn.configure(state='disabled', text="⏳ Останавливаю...")
            
            def do_stop():
                try:
                    self.recognizer.stop()
                except Exception:
                    pass
                self.root.after(0, self._on_stop_complete)
            
            threading.Thread(target=do_stop, daemon=True).start()
        else:
            self.recognizer.start()
            self.toggle_btn.configure(text="⏹ ОСТАНОВИТЬ", bg=ModernStyle.ACCENT_RED)
            self.status_label.configure(text="🔴 Слушаю...", fg=ModernStyle.ACCENT_GREEN)
    
    def _on_stop_complete(self):
        """Вызывается когда stop() завершён (из фонового потока)"""
        try:
            self.toggle_btn.configure(state='normal', text="▶ ЗАПУСТИТЬ", bg=ModernStyle.ACCENT_GREEN)
            self.status_label.configure(text="⏹ Остановлено", fg=ModernStyle.TEXT_SECONDARY)
        except tk.TclError:
            pass  # Окно уже закрыто
    
    def _recognize_once(self):
        self.status_label.configure(text="🎤 Захват...", fg=ModernStyle.ACCENT_YELLOW)
        self.root.update()
        
        def do_recognize():
            result = self.recognizer.recognize_once()
            if result:
                is_new, track_id = self.recognizer.database.add_track(result)
                self._ui_queue.append(('add_track', result, is_new, track_id))
            else:
                self._ui_queue.append(('status', "❌ Не распознано", ModernStyle.ACCENT_RED))
        
        threading.Thread(target=do_recognize, daemon=True).start()
    
    def _open_excel(self):
        excel_path = os.path.abspath(self.recognizer.database.EXCEL_FILE)
        if os.path.exists(excel_path):
            os.startfile(excel_path)
        else:
            messagebox.showinfo("Info", "Excel file is empty. Recognize some tracks first!")
    
    def _show_settings(self):
        """Окно настроек"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Настройки")
        dialog.geometry("400x350")
        dialog.configure(bg=ModernStyle.BG_DARK)
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Заголовок
        tk.Label(
            dialog, text="⚙ Настройки", bg=ModernStyle.BG_DARK,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI Semibold", 16)
        ).pack(pady=(20, 15))
        
        settings_frame = tk.Frame(dialog, bg=ModernStyle.BG_DARK)
        settings_frame.pack(fill='x', padx=30)
        
        # Интервал распознавания
        tk.Label(
            settings_frame, text="Интервал распознавания (сек):",
            bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 11)
        ).pack(anchor='w', pady=(10, 5))
        
        interval_var = tk.StringVar(value=str(self.recognizer.RECOGNITION_INTERVAL))
        interval_entry = tk.Entry(
            settings_frame, textvariable=interval_var, width=10,
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI", 11), insertbackground=ModernStyle.TEXT_PRIMARY
        )
        interval_entry.pack(anchor='w')
        
        # Автозапуск
        autostart_var = tk.BooleanVar(value=self._check_autostart())
        autostart_cb = tk.Checkbutton(
            settings_frame, text="Автозапуск при включении Windows",
            variable=autostart_var, bg=ModernStyle.BG_DARK,
            fg=ModernStyle.TEXT_PRIMARY, selectcolor=ModernStyle.BG_CARD,
            activebackground=ModernStyle.BG_DARK, activeforeground=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI", 11)
        )
        autostart_cb.pack(anchor='w', pady=(20, 5))
        
        # Запуск в трей
        start_minimized_var = tk.BooleanVar(value=self._load_setting('start_minimized', False))
        minimized_cb = tk.Checkbutton(
            settings_frame, text="Запускать свёрнутым в трей",
            variable=start_minimized_var, bg=ModernStyle.BG_DARK,
            fg=ModernStyle.TEXT_PRIMARY, selectcolor=ModernStyle.BG_CARD,
            activebackground=ModernStyle.BG_DARK, activeforeground=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI", 11)
        )
        minimized_cb.pack(anchor='w', pady=(5, 5))
        
        # Кнопки
        btn_frame = tk.Frame(dialog, bg=ModernStyle.BG_DARK)
        btn_frame.pack(pady=30)
        
        def save_settings():
            try:
                interval = int(interval_var.get())
                if interval < 5:
                    interval = 5
                self.recognizer.RECOGNITION_INTERVAL = interval
                self._save_setting('interval', interval)
            except:
                pass
            
            if autostart_var.get():
                self._enable_autostart()
            else:
                self._disable_autostart()
            
            self._save_setting('start_minimized', start_minimized_var.get())
            dialog.destroy()
        
        tk.Button(
            btn_frame, text="Сохранить", bg=ModernStyle.ACCENT_GREEN,
            fg=ModernStyle.BG_DARK, font=("Segoe UI", 11),
            relief='flat', padx=20, pady=5, command=save_settings
        ).pack(side='left', padx=5)
        
        tk.Button(
            btn_frame, text="Отмена", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 11),
            relief='flat', padx=20, pady=5, command=dialog.destroy
        ).pack(side='left', padx=5)
    
    def _show_stats(self):
        """Окно статистики"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Статистика")
        dialog.geometry("450x400")
        dialog.configure(bg=ModernStyle.BG_DARK)
        dialog.transient(self.root)
        
        # Заголовок
        tk.Label(
            dialog, text="📊 Статистика", bg=ModernStyle.BG_DARK,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI Semibold", 16)
        ).pack(pady=(20, 15))
        
        stats = self._get_stats()
        
        stats_frame = tk.Frame(dialog, bg=ModernStyle.BG_CARD)
        stats_frame.pack(fill='x', padx=30, pady=10)
        
        stats_items = [
            ("Всего треков:", str(stats['total'])),
            ("За сегодня:", str(stats['today'])),
            ("За неделю:", str(stats['week'])),
            ("Уникальных артистов:", str(stats['artists'])),
        ]
        
        for label, value in stats_items:
            row = tk.Frame(stats_frame, bg=ModernStyle.BG_CARD)
            row.pack(fill='x', padx=15, pady=8)
            tk.Label(
                row, text=label, bg=ModernStyle.BG_CARD,
                fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 11)
            ).pack(side='left')
            tk.Label(
                row, text=value, bg=ModernStyle.BG_CARD,
                fg=ModernStyle.ACCENT_GREEN, font=("Segoe UI Semibold", 14)
            ).pack(side='right')
        
        # Топ артистов
        if stats['top_artists']:
            tk.Label(
                dialog, text="🎤 Топ артистов:", bg=ModernStyle.BG_DARK,
                fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI Semibold", 12)
            ).pack(anchor='w', padx=30, pady=(20, 10))
            
            top_frame = tk.Frame(dialog, bg=ModernStyle.BG_CARD)
            top_frame.pack(fill='x', padx=30)
            
            for i, (artist, count) in enumerate(stats['top_artists'][:5], 1):
                row = tk.Frame(top_frame, bg=ModernStyle.BG_CARD)
                row.pack(fill='x', padx=15, pady=5)
                tk.Label(
                    row, text=f"{i}. {artist}", bg=ModernStyle.BG_CARD,
                    fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 10)
                ).pack(side='left')
                tk.Label(
                    row, text=f"{count} треков", bg=ModernStyle.BG_CARD,
                    fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 10)
                ).pack(side='right')
    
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
    
    def _on_track_recognized(self, track_info, is_new, is_pending=False, clear_pending=False):
        if clear_pending:
            # Убираем pending из UI
            self._ui_queue.append(('clear_pending',))
            return
        # Track уже добавлен в database в recognition loop, просто обновляем UI
        track_id = self.recognizer.database.get_track_count()
        self._ui_queue.append(('add_track', track_info, is_new, track_id if is_new else None, is_pending))
    
    def _check_ui_queue(self):
        while self._ui_queue:
            item = self._ui_queue.pop(0)
            
            if item[0] == 'add_track':
                track_info, is_new, track_id, is_pending = item[1], item[2], item[3], item[4]
                self._add_track_card(track_info, is_new, track_id, is_pending)
                status = "🎵 " + track_info.get('title', '')[:25]
                if is_pending:
                    status = "⏳ " + track_info.get('title', '')[:25]
                elif is_new:
                    status += f" (#{track_id})"
                
                if is_pending:
                    color = ModernStyle.ACCENT_YELLOW
                elif is_new:
                    color = ModernStyle.ACCENT_GREEN
                else:
                    color = ModernStyle.TEXT_SECONDARY
                self.status_label.configure(text=status, fg=color)
            
            elif item[0] == 'status':
                self.status_label.configure(text=item[1], fg=item[2])
            
            elif item[0] == 'clear_pending':
                # Убираем pending карточку
                for card in self.track_cards[:]:
                    if card.is_pending:
                        self.track_cards.remove(card)
                        card.destroy()
                        break
                self.status_label.configure(text="❌ Не подтверждено", fg=ModernStyle.TEXT_SECONDARY)
        
        self.root.after(100, self._check_ui_queue)
    
    def _add_track_card(self, track_info, is_new=True, track_id=None, is_pending=False):
        track_key = f"{track_info.get('artist', '')} - {track_info.get('title', '')}"
        
        # Для pending - не показывать если трек уже подтверждён (в т.ч. вручную)
        if is_pending:
            if self.recognizer.last_confirmed_track == track_key:
                return  # Тот же трек уже подтверждён, не создаём pending
            for card in self.track_cards[:]:
                if card.is_pending:
                    old_key = f"{card.track_info.get('artist', '')} - {card.track_info.get('title', '')}"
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
                    old_key = f"{card.track_info.get('artist', '')} - {card.track_info.get('title', '')}"
                    if old_key == track_key:
                        # Удаляем pending, создадим новую подтверждённую
                        self.track_cards.remove(card)
                        card.destroy()
                        break
        
        # Не показываем дубликаты (не новые и не pending)
        elif not is_new and not is_pending:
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
            old_card = self.track_cards.pop()
            old_card.destroy()
        
        self._update_count()
        self.canvas.yview_moveto(0)
    
    def _on_pending_dismiss(self, card):
        """Сброс pending — убираем карточку, очищаем pending в recognizer"""
        self.recognizer.clear_pending()
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()
        self._update_count()
    
    def _on_pending_confirm(self, card):
        """Ручное подтверждение — добавляем трек в базу, запоминаем чтобы не показывать pending снова"""
        track_info = card.track_info
        self.recognizer.force_confirm_track(track_info)
        is_new, track_id = self.recognizer.database.add_track(track_info)
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()
        self._add_track_card(track_info, is_new=is_new, track_id=track_id, is_pending=False)
        self._update_count()
        self.status_label.configure(
            text=f"✓ Добавлено: {track_info.get('artist', '')} - {track_info.get('title', '')[:30]}",
            fg=ModernStyle.ACCENT_GREEN
        )
    
    def _on_track_delete(self, card):
        """Удаление трека из базы и интерфейса"""
        track_info = card.track_info
        title = track_info.get('title', '')
        artist = track_info.get('artist', '')
        
        # Удаляем из базы
        self.recognizer.database.delete_track(title, artist)
        
        # Удаляем из интерфейса
        if card in self.track_cards:
            self.track_cards.remove(card)
        card.destroy()
        
        self._update_count()
        self.status_label.configure(
            text=f"Удалено: {title[:20]}...",
            fg=ModernStyle.TEXT_SECONDARY
        )
    
    def _update_count(self):
        total = self.recognizer.database.get_track_count()
        self.count_label.configure(text=f"{total} треков в Excel")
    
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
    app = MusicRecognizerApp()
    app.run()


if __name__ == "__main__":
    main()
