#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🔍 Set Finder - поиск DJ-сетов в стиле melodic house / melodic afro
Ищет на SoundCloud и YouTube по запросам и любимым каналам
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import os
import sys
import subprocess
import webbrowser

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def _format_date(e):
    """Извлекает дату из записи yt-dlp (upload_date YYYYMMDD или timestamp)"""
    ud = e.get('upload_date') or e.get('release_date')
    if ud and len(str(ud)) >= 8:
        s = str(ud)[:8]
        try:
            return f"{s[6:8]}.{s[4:6]}.{s[:4]}"
        except Exception:
            pass
    # Unix timestamp (SoundCloud и др.)
    ts = e.get('timestamp') or e.get('release_timestamp') or e.get('created_at')
    if ts is not None:
        try:
            from datetime import datetime as _dt
            t = int(ts)
            d = _dt.utcfromtimestamp(t)
            return d.strftime("%d.%m.%Y")
        except (ValueError, TypeError, OSError):
            pass
    return ""

# Любимые каналы SoundCloud (последние сеты)
SEED_CHANNELS = [
    "https://soundcloud.com/sunduofficial",
    "https://soundcloud.com/visionmunich",
    "https://soundcloud.com/grouptherapy-record",
    "https://soundcloud.com/peterguzmn",
    "https://soundcloud.com/moeaike",
    "https://soundcloud.com/anton_khabbaz",
    "https://soundcloud.com/kotier",
]

# Жанровые запросы
SEARCH_QUERIES = [
    "afro house DJ set",
    "melodic afro house mix",
    "melodic house DJ set",
    "afro tech mix",
    "melodic house radio show",
    "deep house melodic afro",
    "Sundu radio show",
    "Vision radio melodic",
]

# Артисты для поиска сетов (из твоего плейлиста)
ARTISTS_FOR_SEARCH = [
    "Black Coffee", "Caiiro", "Shimza", "Da Capo", "Karyendasoul", "Nitefreak",
    "Francis Mercier", "Hyenah", "Moojo", "Keinemusik", "&ME", "Rampa",
    "Bun Xapa", "Dlala Thukzin", "Emmanuel Jal", "Anton Khabbaz", "Moeaike",
    "Adriatique", "Artche", "BLOND:ISH", "CamelPhat", "Anjunadeep",
    "Afterlife", "Kyle Watson", "Pablo Fierro", "Mandas", "Citizen Deep",
    "Samm", "Liva K", "Alex Wann", "Bantwanas", "Eli Fola",
]

# Годы для поиска старых сетов
YEARS_OLD = ["2022", "2023", "2024"]

# 1001 Tracklists - Afro House (парсим страницу, достаём YT/SC ссылки)
URL_1001_AFRO = "https://www.1001tracklists.com/genre/afro-house/index.html"


class ModernStyle:
    BG_DARK = "#0d1117"
    BG_CARD = "#161b22"
    BG_HOVER = "#21262d"
    ACCENT = "#58a6ff"
    ACCENT_GREEN = "#3fb950"
    ACCENT_ORANGE = "#FF5500"
    ACCENT_YELLOW = "#d29922"
    TEXT_PRIMARY = "#f0f6fc"
    TEXT_SECONDARY = "#8b949e"
    BORDER = "#30363d"


class SetFinderApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Set Finder — Melodic House / Afro")
        self.root.geometry("750x650")
        self.root.configure(bg=ModernStyle.BG_DARK)
        
        self.results = []
        self.filtered_indices = []
        self.is_searching = False
        
        self._create_ui()
    
    def _create_ui(self):
        header = tk.Frame(self.root, bg=ModernStyle.BG_CARD, height=70)
        header.pack(fill='x')
        header.pack_propagate(False)
        tk.Label(
            header, text="🔍 Set Finder",
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI Semibold", 18)
        ).pack(pady=20)
        
        tk.Label(
            header, text="последние + случайные сеты · YT · SC · 1001",
            bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_SECONDARY,
            font=("Segoe UI", 10)
        ).pack()
        
        # Кнопки поиска
        btn_frame = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        btn_frame.pack(fill='x', padx=20, pady=15)
        
        self.search_btn = tk.Button(
            btn_frame, text="🔎 Искать сеты", bg=ModernStyle.ACCENT_GREEN,
            fg=ModernStyle.BG_DARK, font=("Segoe UI Semibold", 11),
            relief='flat', padx=20, pady=8, cursor="hand2",
            command=self._start_search
        )
        self.search_btn.pack(side='left')
        
        self.open_analyzer_btn = tk.Button(
            btn_frame, text="🎧 Анализировать", bg=ModernStyle.ACCENT,
            fg=ModernStyle.BG_DARK, font=("Segoe UI", 10),
            relief='flat', padx=15, pady=8, cursor="hand2",
            command=self._open_analyzer
        )
        self.open_analyzer_btn.pack(side='left', padx=(10, 0))
        
        self.open_browser_btn = tk.Button(
            btn_frame, text="🌐 Открыть в браузере", bg=ModernStyle.BG_CARD,
            fg=ModernStyle.TEXT_PRIMARY, font=("Segoe UI", 10),
            relief='flat', padx=15, pady=8, cursor="hand2",
            command=self._open_in_browser
        )
        self.open_browser_btn.pack(side='left', padx=(10, 0))
        
        # Режим «Связанные сеты»
        related_frame = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        related_frame.pack(fill='x', padx=20, pady=(10, 0))
        tk.Label(related_frame, text="Связанные (1001 / YT / SC):", bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 9)).pack(side='left', padx=(0, 8))
        self.related_url_var = tk.StringVar()
        related_entry = tk.Entry(related_frame, textvariable=self.related_url_var, width=50, bg=ModernStyle.BG_CARD, fg=ModernStyle.TEXT_PRIMARY, insertbackground=ModernStyle.TEXT_PRIMARY, relief='flat', font=("Segoe UI", 10))
        related_entry.pack(side='left', padx=(0, 8), ipady=4)
        self.related_btn = tk.Button(related_frame, text="🔗 Найти связанные", bg=ModernStyle.ACCENT_ORANGE, fg="white", font=("Segoe UI", 10), relief='flat', padx=12, pady=6, cursor="hand2", command=self._start_related_search)
        self.related_btn.pack(side='left')
        self.related_from_db_btn = tk.Button(related_frame, text="📀 По моей базе (10 треков)", bg=ModernStyle.ACCENT, fg="white", font=("Segoe UI", 10), relief='flat', padx=12, pady=6, cursor="hand2", command=self._start_related_from_db)
        self.related_from_db_btn.pack(side='left', padx=(10, 0))
        
        # Статус поиска — заметная полоска (появляется при поиске)
        self.status_frame = tk.Frame(self.root, bg=ModernStyle.BG_CARD, highlightbackground=ModernStyle.ACCENT_YELLOW, highlightthickness=2, padx=15, pady=10)
        self.progress_label = tk.Label(
            self.status_frame, text="", bg=ModernStyle.BG_CARD, fg=ModernStyle.ACCENT_YELLOW,
            font=("Segoe UI", 12, "bold")
        )
        self.progress_label.pack(fill='x')
        self.progress_label.configure(text="Готов к поиску")
        self.status_frame.pack(fill='x', padx=20, pady=(5, 0))
        
        # Список результатов
        list_frame = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        list_frame.pack(fill='both', expand=True, padx=20, pady=(5, 20))
        
        tk.Label(
            list_frame, text="Найденные сеты (двойной клик — анализировать, кнопка Открыть — в браузере):",
            bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_PRIMARY,
            font=("Segoe UI", 10)
        ).pack(anchor='w')
        
        # Фильтры
        filter_frame = tk.Frame(self.root, bg=ModernStyle.BG_DARK)
        filter_frame.pack(fill='x', padx=20, pady=(5, 0))
        tk.Label(filter_frame, text="Источник:", bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 9)).pack(side='left', padx=(0, 5))
        self.filter_yt = tk.BooleanVar(value=True)
        self.filter_sc = tk.BooleanVar(value=True)
        tk.Checkbutton(filter_frame, text="YT", variable=self.filter_yt, bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_PRIMARY, selectcolor=ModernStyle.BG_CARD, activebackground=ModernStyle.BG_DARK, activeforeground=ModernStyle.TEXT_PRIMARY, command=self._apply_filters).pack(side='left', padx=2)
        tk.Checkbutton(filter_frame, text="SC", variable=self.filter_sc, bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_PRIMARY, selectcolor=ModernStyle.BG_CARD, activebackground=ModernStyle.BG_DARK, activeforeground=ModernStyle.TEXT_PRIMARY, command=self._apply_filters).pack(side='left', padx=2)
        tk.Label(filter_frame, text="  Год:", bg=ModernStyle.BG_DARK, fg=ModernStyle.TEXT_SECONDARY, font=("Segoe UI", 9)).pack(side='left', padx=(15, 5))
        self.filter_year = tk.StringVar(value="все")
        year_combo = ttk.Combobox(filter_frame, textvariable=self.filter_year, values=["все", "2025", "2024", "2023", "2022"], width=6, state="readonly")
        year_combo.pack(side='left', padx=2)
        year_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_filters())
        
        self.tree = ttk.Treeview(
            list_frame, columns=("title", "duration", "date", "source"),
            show="headings", height=18,
            selectmode="browse"
        )
        self.tree.heading("title", text="Название")
        self.tree.heading("duration", text="Длительность")
        self.tree.heading("date", text="Дата")
        self.tree.heading("source", text="Источник")
        self.tree.column("title", width=350)
        self.tree.column("duration", width=70)
        self.tree.column("date", width=80)
        self.tree.column("source", width=70)
        
        scrollbar = ttk.Scrollbar(list_frame, command=self.tree.yview)
        
        self.tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.bind('<Double-1>', self._on_double_click)
        self.tree.bind('<Return>', self._on_double_click)
        
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("Treeview",
            background=ModernStyle.BG_CARD, foreground=ModernStyle.TEXT_PRIMARY,
            fieldbackground=ModernStyle.BG_CARD, rowheight=24)
        style.configure("Treeview.Heading", background=ModernStyle.BG_HOVER, foreground=ModernStyle.TEXT_PRIMARY)
        style.map("Treeview", background=[('selected', ModernStyle.ACCENT)])
    
    def _apply_filters(self):
        """Применяет фильтры и перестраивает список"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.filtered_indices = []
        yr = self.filter_year.get()
        show_yt = self.filter_yt.get()
        show_sc = self.filter_sc.get()
        for i, r in enumerate(self.results):
            src = r.get('source', '')
            if 'YT' in src or src == '1001→YT' or src == '1001':
                if not show_yt:
                    continue
            elif 'SC' in src or src == '1001→SC':
                if not show_sc:
                    continue
            if yr != "все":
                date_str = r.get('date', '')
                if not date_str or date_str.split('.')[-1] != yr:
                    continue
            self.filtered_indices.append(i)
            self.tree.insert("", tk.END, values=(
                r['title'], r['duration'], r.get('date', ''), r['source']
            ))
    
    def _start_related_search(self):
        """Запуск поиска связанных сетов: 1001 треклист или YT/SC сет"""
        url = (self.related_url_var.get() or "").strip()
        if not url:
            messagebox.showinfo("Связанные сеты", "Вставьте URL треклиста 1001 или сета YT/SC")
            return
        is_1001 = "1001tracklists.com/tracklist/" in url or "1001.tl/" in url
        is_media = "youtube.com" in url or "youtu.be" in url or "soundcloud.com" in url
        if not is_1001 and not is_media:
            messagebox.showinfo("Связанные сеты", "URL должен быть с 1001tracklists.com, YouTube или SoundCloud")
            return
        if self.is_searching:
            return
        self.is_searching = True
        self.search_btn.configure(state='disabled')
        self.related_btn.configure(state='disabled', text="⏳ Ищу...")
        self.related_from_db_btn.configure(state='disabled')
        self.progress_label.configure(text="⏳ Ищем связанные сеты...", fg=ModernStyle.ACCENT_YELLOW)
        self.status_frame.configure(highlightbackground=ModernStyle.ACCENT_YELLOW)
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.results.clear()
        target = self._do_related_search if is_1001 else self._do_related_from_media
        threading.Thread(target=lambda: target(url), daemon=True).start()
    
    def _do_related_search(self, tracklist_url):
        """По цепочке: треклист -> треки -> 'played by' -> другие треклисты -> YT/SC"""
        import re
        import requests
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        seen_urls = set()
        seen_tracklists = set()
        base = "https://www.1001tracklists.com"
        try:
            # Нормализуем URL (1001.tl -> полный)
            if "1001.tl/" in tracklist_url:
                try:
                    r = requests.head(tracklist_url, headers=headers, timeout=5, allow_redirects=True)
                    tracklist_url = r.url
                except Exception:
                    pass
            if not tracklist_url.startswith("http"):
                tracklist_url = "https://" + tracklist_url
            tracklist_url = tracklist_url.split("?")[0]
            
            # 1. Загружаем треклист, достаём ссылки на треки
            self.root.after(0, lambda: self.progress_label.configure(text="Загрузка треклиста..."))
            r = requests.get(tracklist_url, headers=headers, timeout=15)
            r.raise_for_status()
            html = r.text
            track_links = re.findall(r'href="(/track/[a-zA-Z0-9]+/[^"]+\.html)"', html)
            track_links = list(dict.fromkeys(track_links))[:12]  # до 12 треков, без дублей
            
            # 2. Для каждого трека — страница "played by", собираем треклисты
            related_tracklists = []
            for i, path in enumerate(track_links):
                self.root.after(0, lambda i=i, n=len(track_links): self.progress_label.configure(
                    text=f"Трек {i+1}/{n}: ищем сеты..."
                ))
                try:
                    url = base + path
                    r2 = requests.get(url, headers=headers, timeout=10)
                    r2.raise_for_status()
                    page = r2.text
                    for m in re.finditer(r'href="(/tracklist/[a-zA-Z0-9]+/[^"]+\.html)"', page):
                        tl = m.group(1)
                        if tl not in seen_tracklists:
                            seen_tracklists.add(tl)
                            related_tracklists.append(tl)
                except Exception:
                    pass
            
            # 3. Для каждого связанного треклиста — ищем YT/SC
            self.root.after(0, lambda: self.progress_label.configure(text="Достаём ссылки YT/SC..."))
            for i, path in enumerate(related_tracklists[:25]):
                self.root.after(0, lambda i=i, n=min(25, len(related_tracklists)): self.progress_label.configure(
                    text=f"Треклист {i+1}/{n}..."
                ))
                try:
                    url = base + path
                    r3 = requests.get(url, headers=headers, timeout=10)
                    r3.raise_for_status()
                    page = r3.text
                    title_match = re.search(r'<title>([^<]+)', page)
                    title = (title_match.group(1) if title_match else path).split(' | ')[0][:80]
                    # YouTube embed
                    for m in re.finditer(r'youtube\.com/embed/([a-zA-Z0-9_-]{11})', page):
                        yt_url = f'https://www.youtube.com/watch?v={m.group(1)}'
                        if yt_url not in seen_urls:
                            seen_urls.add(yt_url)
                            self.results.append({'url': yt_url, 'title': title, 'duration': '', 'date': '', 'source': '1001→YT'})
                        break
                    else:
                        for m in re.finditer(r'"(https?://[^"]*soundcloud\.com/[^"]+)"', page):
                            sc = m.group(1).replace('\\/', '/').split('?')[0].rstrip('"')
                            if ('/sets/' in sc or '/tracks/' in sc or '/playlists/' in sc) and sc not in seen_urls:
                                seen_urls.add(sc)
                                self.results.append({'url': sc, 'title': title, 'duration': '', 'date': '', 'source': '1001→SC'})
                                break
                except Exception:
                    pass
        except Exception as e:
            self.root.after(0, lambda err=str(e): messagebox.showerror("Ошибка", f"Связанные сеты: {err}"))
        finally:
            self.root.after(0, self._on_related_done)
    
    def _on_related_done(self):
        self.is_searching = False
        self.search_btn.configure(state='normal')
        self.related_btn.configure(state='normal', text="🔗 Найти связанные")
        self.related_from_db_btn.configure(state='normal')
        self.progress_label.configure(text=f"✓ Найдено: {len(self.results)} связанных сетов", fg=ModernStyle.ACCENT_GREEN)
        self.status_frame.configure(highlightbackground=ModernStyle.BORDER)
        self._apply_filters()
    
    def _start_related_from_db(self):
        """Связанные сеты по случайным 10 трекам из базы"""
        if self.is_searching:
            return
        try:
            from music_recognizer import MusicDatabase
            db = MusicDatabase(db_path=os.path.join(SCRIPT_DIR, "recognized_tracks.db"))
            tracks = db.get_random_tracks(10)
            if not tracks:
                messagebox.showinfo("По базе", "База пуста. Сначала распознай треки в Music Recognizer.")
                return
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть базу: {e}")
            return
        self.is_searching = True
        self.search_btn.configure(state='disabled')
        self.related_btn.configure(state='disabled')
        self.related_from_db_btn.configure(state='disabled', text="⏳ Ищу...")
        self.progress_label.configure(text="⏳ Ищем по базе...", fg=ModernStyle.ACCENT_YELLOW)
        self.status_frame.configure(highlightbackground=ModernStyle.ACCENT_YELLOW)
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.results.clear()
        threading.Thread(target=lambda: self._do_related_from_db(tracks), daemon=True).start()
    
    def _do_related_from_db(self, tracks):
        """Треки из базы → 1001 → played by → YT/SC (fallback: YT/SC по артисту)"""
        import re
        import requests
        from urllib.parse import quote_plus
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'en-US,en;q=0.9',
        }
        base = "https://www.1001tracklists.com"
        seen_urls = set()
        seen_tracklists = set()
        
        try:
            for i, row in enumerate(tracks):
                # row: (id, title, artist, album, spotify_url, soundcloud_url, youtube_music_url, recognized_at)
                artist = row[2] if len(row) > 2 else ""
                title = row[1] if len(row) > 1 else ""
                q = f"{artist} {title}".replace('-', ' ').strip()
                self.root.after(0, lambda i=i, n=len(tracks): self.progress_label.configure(
                    text=f"Трек {i+1}/{n}: {q[:45]}..."
                ))
                related_tracklists = []
                try:
                    search_url = f"{base}/search/track/?q={quote_plus(q[:60])}"
                    r = requests.get(search_url, headers=headers, timeout=10)
                    if r.status_code == 200:
                        track_links = re.findall(r'href="(/track/[a-zA-Z0-9]+/[^"]+\.html)"', r.text)
                        for path in track_links[:2]:
                            try:
                                tr = requests.get(base + path, headers=headers, timeout=8)
                                if tr.status_code == 200:
                                    for m in re.finditer(r'href="(/tracklist/[a-zA-Z0-9]+/[^"]+\.html)"', tr.text):
                                        tl = m.group(1)
                                        if tl not in seen_tracklists:
                                            seen_tracklists.add(tl)
                                            related_tracklists.append(tl)
                            except Exception:
                                pass
                except Exception:
                    pass
                for path in related_tracklists[:5]:
                    try:
                        r2 = requests.get(base + path, headers=headers, timeout=8)
                        if r2.status_code != 200:
                            continue
                        page = r2.text
                        title_m = re.search(r'<title>([^<]+)', page)
                        title_str = (title_m.group(1) if title_m else path).split(' | ')[0][:80]
                        for m in re.finditer(r'youtube\.com/embed/([a-zA-Z0-9_-]{11})', page):
                            u = f'https://www.youtube.com/watch?v={m.group(1)}'
                            if u not in seen_urls:
                                seen_urls.add(u)
                                self.results.append({'url': u, 'title': title_str, 'duration': '', 'date': '', 'source': '1001→YT'})
                            break
                        else:
                            for m in re.finditer(r'"(https?://[^"]*soundcloud\.com/[^"]+)"', page):
                                sc = m.group(1).replace('\\/', '/').split('?')[0].rstrip('"')
                                if ('/sets/' in sc or '/tracks/' in sc) and sc not in seen_urls:
                                    seen_urls.add(sc)
                                    self.results.append({'url': sc, 'title': title_str, 'duration': '', 'date': '', 'source': '1001→SC'})
                                    break
                    except Exception:
                        pass
                # Fallback: 1001 поиск не дал треклистов (JS) — ищем "Artist DJ set" в YT/SC
                if not related_tracklists and artist:
                    try:
                        import yt_dlp
                        ydl_opts = {'quiet': True, 'no_warnings': True, 'ignoreerrors': True}
                        for prefix in ["ytsearch3", "scsearch3"]:
                            try:
                                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                    info = ydl.extract_info(f"{prefix}:{artist[:40]} DJ set", download=False)
                                    if info and info.get('entries'):
                                        for e in info['entries'][:2]:
                                            if not e or not e.get('url'):
                                                continue
                                            u = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                            if u and u not in seen_urls:
                                                seen_urls.add(u)
                                                src = "YT" if "youtube" in u else "SC"
                                                self.results.append({
                                                    'url': u, 'title': (e.get('title') or '')[:80],
                                                    'duration': str(e.get('duration_string') or ''),
                                                    'date': _format_date(e), 'source': f'{src} (по артисту)'
                                                })
                            except Exception:
                                pass
                    except Exception:
                        pass
        except Exception as e:
            self.root.after(0, lambda err=str(e): messagebox.showerror("Ошибка", f"По базе: {err}"))
        finally:
            self.root.after(0, self._on_related_from_db_done)
    
    def _on_related_from_db_done(self):
        self.is_searching = False
        self.search_btn.configure(state='normal')
        self.related_btn.configure(state='normal', text="🔗 Найти связанные")
        self.related_from_db_btn.configure(state='normal', text="📀 По моей базе (10 треков)")
        self.progress_label.configure(text=f"✓ Найдено: {len(self.results)} сетов по базе", fg=ModernStyle.ACCENT_GREEN)
        self.status_frame.configure(highlightbackground=ModernStyle.BORDER)
        self._apply_filters()
    
    def _do_related_from_media(self, url):
        """YT/SC сет: анализируем треки → ищем связанные через 1001 и YT/SC"""
        import re
        import requests
        from urllib.parse import quote_plus
        
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        base = "https://www.1001tracklists.com"
        seen_urls = set()
        seen_tracklists = set()
        
        def progress(txt, pct):
            self.root.after(0, lambda: self.progress_label.configure(text=txt))
        
        try:
            # 1. Анализ сета через Shazam
            self.root.after(0, lambda: self.progress_label.configure(text="Анализ сета (Shazam)..."))
            from set_analyzer import analyze_set_extract_tracks
            tracks = analyze_set_extract_tracks(url, interval=30, progress_callback=progress)
            tracks = tracks[:10]  # до 10 треков
            if not tracks:
                self.root.after(0, lambda: messagebox.showinfo("Связанные", "Не удалось определить треки. Проверьте ссылку и интернет."))
                return
            
            # 2. Для каждого трека: 1001 → played by, или YT/SC fallback
            for i, t in enumerate(tracks):
                q = f"{t['artist']} {t['title']}".replace('-', ' ').strip()
                self.root.after(0, lambda i=i, n=len(tracks): self.progress_label.configure(
                    text=f"Трек {i+1}/{n}: {q[:40]}..."
                ))
                related_tracklists = []
                
                # Пробуем 1001 поиск по треку
                try:
                    search_url = f"{base}/search/track/?q={quote_plus(q[:60])}"
                    r = requests.get(search_url, headers=headers, timeout=10)
                    if r.status_code == 200:
                        track_links = re.findall(r'href="(/track/[a-zA-Z0-9]+/[^"]+\.html)"', r.text)
                        for path in track_links[:2]:  # первые 2 результата
                            try:
                                tr = requests.get(base + path, headers=headers, timeout=8)
                                if tr.status_code == 200:
                                    for m in re.finditer(r'href="(/tracklist/[a-zA-Z0-9]+/[^"]+\.html)"', tr.text):
                                        tl = m.group(1)
                                        if tl not in seen_tracklists:
                                            seen_tracklists.add(tl)
                                            related_tracklists.append(tl)
                            except Exception:
                                pass
                except Exception:
                    pass
                
                # Из треклистов 1001 достаём YT/SC
                for path in related_tracklists[:5]:
                    try:
                        r2 = requests.get(base + path, headers=headers, timeout=8)
                        if r2.status_code != 200:
                            continue
                        page = r2.text
                        title_m = re.search(r'<title>([^<]+)', page)
                        title = (title_m.group(1) if title_m else path).split(' | ')[0][:80]
                        for m in re.finditer(r'youtube\.com/embed/([a-zA-Z0-9_-]{11})', page):
                            u = f'https://www.youtube.com/watch?v={m.group(1)}'
                            if u not in seen_urls:
                                seen_urls.add(u)
                                self.results.append({'url': u, 'title': title, 'duration': '', 'date': '', 'source': '1001→YT'})
                            break
                        else:
                            for m in re.finditer(r'"(https?://[^"]*soundcloud\.com/[^"]+)"', page):
                                sc = m.group(1).replace('\\/', '/').split('?')[0].rstrip('"')
                                if ('/sets/' in sc or '/tracks/' in sc) and sc not in seen_urls:
                                    seen_urls.add(sc)
                                    self.results.append({'url': sc, 'title': title, 'duration': '', 'date': '', 'source': '1001→SC'})
                                    break
                    except Exception:
                        pass
                
                # Fallback: поиск YT/SC по артисту "Artist DJ set"
                if not related_tracklists:
                    artist = t.get('artist', '')[:30]
                    if artist:
                        try:
                            import yt_dlp
                            ydl_opts = {'quiet': True, 'no_warnings': True, 'ignoreerrors': True}
                            for prefix in ["ytsearch3", "scsearch3"]:
                                try:
                                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                        info = ydl.extract_info(f"{prefix}:{artist} DJ set", download=False)
                                        if info and info.get('entries'):
                                            for e in info['entries'][:2]:
                                                if not e or not e.get('url'):
                                                    continue
                                                u = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                                if u and u not in seen_urls:
                                                    seen_urls.add(u)
                                                    src = "YT" if "youtube" in u else "SC"
                                                    self.results.append({
                                                        'url': u, 'title': (e.get('title') or '')[:80],
                                                        'duration': str(e.get('duration_string') or ''),
                                                        'date': _format_date(e), 'source': f'{src} (по артисту)'
                                                    })
                                except Exception:
                                    pass
                        except Exception:
                            pass
        except Exception as e:
            self.root.after(0, lambda err=str(e): messagebox.showerror("Ошибка", f"Связанные сеты: {err}"))
        finally:
            self.root.after(0, self._on_related_done)
    
    def _start_search(self):
        if self.is_searching:
            return
        self.is_searching = True
        self.search_btn.configure(state='disabled', text="⏳ Поиск...")
        self.related_btn.configure(state='disabled')
        self.related_from_db_btn.configure(state='disabled')
        self.progress_label.configure(text="⏳ Идёт поиск...", fg=ModernStyle.ACCENT_YELLOW)
        self.status_frame.configure(highlightbackground=ModernStyle.ACCENT_YELLOW)
        
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.results.clear()
        
        threading.Thread(target=self._do_search, daemon=True).start()
    
    def _fetch_1001_tracklists(self, seen_urls):
        """Парсит 1001 Tracklists genre page, достаёт ссылки на YT/SC"""
        import re
        import requests
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        try:
            r = requests.get(URL_1001_AFRO, headers=headers, timeout=15)
            r.raise_for_status()
            html = r.text
            # Ссылки на треклисты: /tracklist/xxx/slug.html
            tracklist_links = re.findall(r'href="(/tracklist/[a-z0-9]+/[^"]+\.html)"', html)
            for path in tracklist_links[:15]:  # первые 15
                try:
                    url = 'https://www.1001tracklists.com' + path
                    r2 = requests.get(url, headers=headers, timeout=10)
                    r2.raise_for_status()
                    page = r2.text
                    title_match = re.search(r'<title>([^<]+)', page)
                    title = (title_match.group(1) if title_match else path).split(' | ')[0][:80]
                    # YouTube embed
                    for m in re.finditer(r'youtube\.com/embed/([a-zA-Z0-9_-]{11})', page):
                        vid = m.group(1)
                        yt_url = f'https://www.youtube.com/watch?v={vid}'
                        if yt_url not in seen_urls:
                            seen_urls.add(yt_url)
                            self.results.append({'url': yt_url, 'title': title, 'duration': '', 'date': '', 'source': '1001→YT'})
                        break  # один YT на треклист
                    else:
                        # SoundCloud - player URL или прямые ссылки
                        for m in re.finditer(r'"(https?://[^"]*soundcloud\.com/[^"]+)"', page):
                            sc = m.group(1).replace('\\/', '/').split('?')[0].rstrip('"')
                            if '/sets/' in sc or '/tracks/' in sc or '/playlists/' in sc:
                                if sc not in seen_urls:
                                    seen_urls.add(sc)
                                    self.results.append({'url': sc, 'title': title, 'duration': '', 'date': '', 'source': '1001→SC'})
                                break
                except Exception:
                    pass
        except Exception:
            pass
    
    def _do_search(self):
        try:
            import yt_dlp
            
            seen_urls = set()
            
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'ignoreerrors': True,
            }
            
            # 1. Поиск по жанрам — последние и популярные (SoundCloud + YouTube)
            queries = SEARCH_QUERIES
            for i, q in enumerate(queries):
                self.root.after(0, lambda i=i, q=q: self.progress_label.configure(
                    text=f"Поиск: {q}..."
                ))
                
                for prefix in ["scsearch8", "ytsearch8"]:
                    url = f"{prefix}:{q}"
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(url, download=False)
                            if info and info.get('entries'):
                                for e in info['entries']:
                                    if not e or not e.get('url'):
                                        continue
                                    url_clean = e.get('url', '').split('?')[0]
                                    if url_clean in seen_urls:
                                        continue
                                    d = e.get('duration')
                                    if d is not None and isinstance(d, (int, float)) and 0 < d < 300:
                                        continue  # пропускаем только очень короткие (<5 мин)
                                    seen_urls.add(url_clean)
                                    title = e.get('title') or e.get('id', 'Unknown')
                                    dur = e.get('duration_string') or e.get('duration') or ''
                                    if isinstance(dur, (int, float)):
                                        dur = f"{int(dur)//60}:{int(dur)%60:02d}"
                                    source = "SC" if "soundcloud" in url_clean else "YT"
                                    self.results.append({
                                        'url': e.get('webpage_url') or e.get('url') or url_clean,
                                        'title': title[:80] + ('...' if len(title) > 80 else ''),
                                        'duration': str(dur),
                                        'date': _format_date(e),
                                        'source': source
                                    })
                    except Exception:
                        pass
            
            # 2. Последние сеты с любимых каналов SC
            for i, channel_url in enumerate(SEED_CHANNELS):
                self.root.after(0, lambda i=i, c=channel_url: self.progress_label.configure(
                    text=f"Канал: {c.split('/')[-1]}..."
                ))
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(channel_url, download=False)
                        if info and info.get('entries'):
                            for e in list(info['entries'])[:8]:
                                if not e or not e.get('url'):
                                    continue
                                url_clean = e.get('url', '').split('?')[0]
                                if url_clean in seen_urls:
                                    continue
                                ed = e.get('duration')
                                if ed is not None and isinstance(ed, (int, float)) and 0 < ed < 300:
                                    continue
                                seen_urls.add(url_clean)
                                title = e.get('title') or e.get('id', 'Unknown')
                                dur = e.get('duration_string') or ''
                                if isinstance(ed, (int, float)):
                                    dur = f"{int(ed)//60}:{int(ed)%60:02d}"
                                source = "SC"
                                self.results.append({
                                    'url': e.get('webpage_url') or e.get('url') or url_clean,
                                    'title': title[:80] + ('...' if len(title) > 80 else ''),
                                    'duration': str(dur),
                                    'date': _format_date(e),
                                    'source': source
                                })
                except Exception:
                    pass
            
            # 3. Последнее от артистов (YT по дате + SC)
            for artist in ARTISTS_FOR_SEARCH[:10]:
                self.root.after(0, lambda a=artist: self.progress_label.configure(
                    text=f"Артист: {a}..."
                ))
                q = f"{artist} DJ set"
                for prefix in ["ytsearchdate6", "scsearch5"]:
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(f"{prefix}:{q}", download=False)
                            if info and info.get('entries'):
                                for e in info['entries']:
                                    if not e or not e.get('url'):
                                        continue
                                    url_clean = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                    if not url_clean or url_clean in seen_urls:
                                        continue
                                    d = e.get('duration')
                                    if d is not None and isinstance(d, (int, float)) and 0 < d < 300:
                                        continue
                                    seen_urls.add(url_clean)
                                    title = (e.get('title') or 'Unknown')[:80]
                                    dur = e.get('duration_string') or (f"{int(d)//60}:{int(d)%60:02d}" if d else "")
                                    src = "YT" if "youtube" in str(e.get('webpage_url') or e.get('url') or "").lower() else "SC"
                                    self.results.append({
                                        'url': e.get('webpage_url') or e.get('url'),
                                        'title': title + ('...' if len(str(e.get('title', ''))) > 80 else ''),
                                        'duration': str(dur),
                                        'date': _format_date(e),
                                        'source': src
                                    })
                    except Exception:
                        pass
            
            # 4. Случайные/старые сеты (по годам)
            for year in YEARS_OLD:
                self.root.after(0, lambda y=year: self.progress_label.configure(
                    text=f"Прошлое: afro house {y}..."
                ))
                for q in [f"afro house {year}", f"melodic house {year}"]:
                    for prefix in ["scsearch3", "ytsearch3"]:
                        try:
                            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                info = ydl.extract_info(f"{prefix}:{q}", download=False)
                                if info and info.get('entries'):
                                    for e in info['entries']:
                                        if not e or not e.get('url'):
                                            continue
                                        url_clean = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                        if url_clean in seen_urls:
                                            continue
                                        d = e.get('duration')
                                        if d is not None and isinstance(d, (int, float)) and 0 < d < 300:
                                            continue
                                        seen_urls.add(url_clean)
                                        title = (e.get('title') or 'Unknown')[:80]
                                        dur = e.get('duration_string') or (f"{int(d)//60}:{int(d)%60:02d}" if d else "")
                                        src = "SC" if "soundcloud" in url_clean else "YT"
                                        self.results.append({
                                            'url': e.get('webpage_url') or e.get('url'),
                                            'title': title + ('...' if len(str(e.get('title', ''))) > 80 else ''),
                                            'duration': str(dur),
                                            'date': _format_date(e),
                                            'source': src
                                        })
                        except Exception:
                            pass
            
            # 5. 1001 Tracklists — пробуем парсинг; если пусто — ищем в YT/SC по запросу
            self.root.after(0, lambda: self.progress_label.configure(text="1001 Tracklists..."))
            before = len(self.results)
            self._fetch_1001_tracklists(seen_urls)
            if len(self.results) == before:  # парсинг не сработал (JS-страница)
                for q in ["1001tracklists afro house", "afro house 1001 tracklists"]:
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(f"ytsearch5:{q}", download=False)
                            if info and info.get('entries'):
                                for e in info['entries']:
                                    if not e or not (e.get('url') or e.get('webpage_url')):
                                        continue
                                    url_clean = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                    if not url_clean or url_clean in seen_urls:
                                        continue
                                    d = e.get('duration')
                                    if d is not None and isinstance(d, (int, float)) and 0 < d < 300:
                                        continue
                                    seen_urls.add(url_clean)
                                    title = (e.get('title') or 'Unknown')[:80]
                                    dur = e.get('duration_string') or (f"{int(d)//60}:{int(d)%60:02d}" if d else "")
                                    self.results.append({
                                        'url': e.get('webpage_url') or e.get('url'),
                                        'title': title + ('...' if len(str(e.get('title', ''))) > 80 else ''),
                                        'duration': str(dur),
                                        'date': _format_date(e),
                                        'source': "1001"
                                    })
                    except Exception:
                        pass
            
            # 6. Поиск по артистам: "Artist DJ set" (общий, не только последнее)
            for artist in ARTISTS_FOR_SEARCH[:12]:
                self.root.after(0, lambda a=artist: self.progress_label.configure(
                    text=f"Артист: {a}..."
                ))
                q = f"{artist} DJ set"
                for prefix in ["scsearch3", "ytsearch3"]:
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(f"{prefix}:{q}", download=False)
                            if info and info.get('entries'):
                                for e in info['entries']:
                                    if not e or not e.get('url'):
                                        continue
                                    url_clean = (e.get('webpage_url') or e.get('url') or '').split('?')[0]
                                    if not url_clean or url_clean in seen_urls:
                                        continue
                                    d = e.get('duration')
                                    if d is not None and isinstance(d, (int, float)) and 0 < d < 300:
                                        continue
                                    seen_urls.add(url_clean)
                                    title = (e.get('title') or 'Unknown')[:80]
                                    dur = e.get('duration_string') or (f"{int(d)//60}:{int(d)%60:02d}" if d else "")
                                    src = "SC" if "soundcloud" in url_clean else "YT"
                                    self.results.append({
                                        'url': e.get('webpage_url') or e.get('url'),
                                        'title': title + ('...' if len(str(e.get('title', ''))) > 80 else ''),
                                        'duration': str(dur),
                                        'date': _format_date(e),
                                        'source': src
                                    })
                    except Exception:
                        pass
            
        except Exception as e:
            self.root.after(0, lambda err=str(e): messagebox.showerror("Ошибка поиска", err))
        finally:
            self.root.after(0, self._on_search_done)
    
    def _on_search_done(self):
        self.is_searching = False
        self.search_btn.configure(state='normal', text="🔎 Искать сеты")
        self.related_btn.configure(state='normal', text="🔗 Найти связанные")
        self.related_from_db_btn.configure(state='normal')
        self.progress_label.configure(text=f"✓ Найдено: {len(self.results)} сетов", fg=ModernStyle.ACCENT_GREEN)
        self.status_frame.configure(highlightbackground=ModernStyle.BORDER)
        self._apply_filters()
    
    def _get_selected_url(self):
        sel = self.tree.selection()
        if not sel:
            return None
        idx = self.tree.index(sel[0])
        if 0 <= idx < len(self.filtered_indices):
            return self.results[self.filtered_indices[idx]]['url']
        return None
    
    def _on_double_click(self, event):
        url = self._get_selected_url()
        if url:
            self._run_analyzer(url)
    
    def _run_analyzer(self, url):
        """Запускает Set Analyzer с заданным URL"""
        analyzer_script = os.path.join(SCRIPT_DIR, "set_analyzer.py")
        if not os.path.exists(analyzer_script):
            messagebox.showwarning("", "set_analyzer.py не найден")
            return
        try:
            subprocess.Popen(
                [sys.executable, analyzer_script, url],
                cwd=SCRIPT_DIR,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
            )
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))
    
    def _open_analyzer(self):
        url = self._get_selected_url()
        if url:
            self._run_analyzer(url)
        else:
            self._run_analyzer("")
    
    def _open_in_browser(self):
        url = self._get_selected_url()
        if url:
            webbrowser.open(url)
        else:
            messagebox.showinfo("", "Выберите сет из списка")
    
    def run(self):
        self.root.mainloop()


def main():
    app = SetFinderApp()
    app.run()


if __name__ == "__main__":
    main()
