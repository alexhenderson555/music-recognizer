#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Music Recognizer - распознавание музыки из системного аудио
Работает как Shazam для всего, что играет на компьютере
Использует AudD API (бесплатно до 300 запросов/день)
"""

import threading
import time
import sqlite3
import os
import io
import wave
import base64
import sys
import json
import csv
import shutil
import subprocess
import unicodedata
import logging.handlers
from datetime import datetime
from urllib.parse import quote

# Патч для скрытия консольных окон FFmpeg на Windows
if sys.platform == 'win32':
    class _HiddenPopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            if 'startupinfo' not in kwargs:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = subprocess.SW_HIDE
                kwargs['startupinfo'] = si
            if 'creationflags' not in kwargs:
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            super().__init__(*args, **kwargs)
    subprocess.Popen = _HiddenPopen

import numpy as np
import requests
import pyaudiowpatch as pyaudio
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

# Фикс для вывода в консоль Windows
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except:
        pass

import logging

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_LOG_PATH = os.path.join(_BASE_DIR, "recognizer.log")
_EVENTS_LOG_PATH = os.path.join(_BASE_DIR, "recognizer_events.log")
_APP_STATE_PATH = os.path.join(_BASE_DIR, "app_state.json")
_AUDD_USAGE_PATH = os.path.join(_BASE_DIR, "audd_usage.json")
_VACUUM_EVERY_LAUNCHES = 20


def _setup_logging():
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.handlers.RotatingFileHandler(
        _LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setLevel(logging.INFO)
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setLevel(logging.INFO)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    ev = logging.handlers.RotatingFileHandler(
        _EVENTS_LOG_PATH, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    ev.setLevel(logging.INFO)
    ev.setFormatter(fmt)
    events = logging.getLogger("recognizer.events")
    events.handlers.clear()
    events.setLevel(logging.INFO)
    events.addHandler(ev)
    events.propagate = False


_setup_logging()
logger = logging.getLogger(__name__)
events_logger = logging.getLogger("recognizer.events")


class CaptureAborted(Exception):
    """Захват прерван (Стоп / закрытие) — не считать ошибкой API."""



def _ensure_settings_from_example():
    """If settings.json is missing, copy settings.example.json (first run)."""
    path = os.path.join(_BASE_DIR, "settings.json")
    example = os.path.join(_BASE_DIR, "settings.example.json")
    if os.path.isfile(path) or not os.path.isfile(example):
        return
    try:
        shutil.copyfile(example, path)
        logger.info("Created settings.json from settings.example.json")
    except Exception as e:
        logger.warning("Could not create settings.json from example: %s", e)


def ensure_settings_file_exists():
    """Public hook for GUI/tray: create settings.json from example when missing."""
    _ensure_settings_from_example()


def _load_settings_dict():
    _ensure_settings_from_example()
    path = os.path.join(_BASE_DIR, "settings.json")
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.warning("settings.json read failed: %s", e)
    return {}


def parse_shazam_track_meta(track):
    """Альбом и URL обложки из объекта track Shazam."""
    album = ""
    cover = ""
    images = track.get("images") or {}
    if isinstance(images, dict):
        cover = (
            images.get("coverart")
            or images.get("coverarthq")
            or images.get("background")
            or ""
        )
        if not cover:
            for v in images.values():
                if isinstance(v, str) and v.startswith("http"):
                    cover = v
                    break
    for sec in track.get("sections") or []:
        if sec.get("type") == "SONG":
            for meta in sec.get("metadata") or []:
                if (meta.get("title") or "").lower() == "album":
                    album = meta.get("text") or ""
                    break
    return album.strip(), cover.strip()


def _audd_can_use(settings):
    """Не превышать дневной лимит AudD (счётчик в audd_usage.json)."""
    limit = int(settings.get("audd_daily_limit", 100))
    if limit <= 0:
        return True
    today = datetime.now().strftime("%Y-%m-%d")
    data = {}
    try:
        with open(_AUDD_USAGE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        pass
    if data.get("date") != today:
        return True
    return int(data.get("count", 0)) < limit


def _audd_record_call():
    today = datetime.now().strftime("%Y-%m-%d")
    data = {}
    try:
        with open(_AUDD_USAGE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        pass
    if data.get("date") != today:
        data = {"date": today, "count": 0}
    data["count"] = int(data.get("count", 0)) + 1
    try:
        with open(_AUDD_USAGE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception as e:
        logger.warning("audd_usage write failed: %s", e)


def try_lastfm_scrobble(track_info, settings):
    """Опциональный scrobble на Last.fm (нужны ключи в settings.json)."""
    if not settings.get("lastfm_session_key") or not settings.get("lastfm_api_key"):
        return
    try:
        import pylast
    except ImportError:
        return
    api_key = (settings.get("lastfm_api_key") or "").strip()
    api_secret = (settings.get("lastfm_api_secret") or "").strip()
    session_key = (settings.get("lastfm_session_key") or "").strip()
    if not (api_key and api_secret and session_key):
        return
    try:
        network = pylast.LastFMNetwork(
            api_key=api_key,
            api_secret=api_secret,
            session_key=session_key,
        )
        network.scrobble(
            artist=track_info.get("artist", "Unknown"),
            title=track_info.get("title", "Unknown"),
            timestamp=int(time.time()),
        )
        events_logger.info(
            "last.fm scrobble: %s - %s",
            track_info.get("artist"),
            track_info.get("title"),
        )
    except Exception as e:
        logger.warning("Last.fm scrobble failed: %s", e)


def try_lastfm_scrobble_async(track_info, settings):
    """Scrobble в отдельном потоке — не задерживает цикл распознавания."""
    threading.Thread(
        target=lambda: try_lastfm_scrobble(track_info, settings),
        daemon=True,
    ).start()


def compute_track_dedupe_key(title, artist):
    """
    Стабильный ключ для сравнения треков: пробелы, регистр, NFC-Unicode.
    Одинаковые логически «Artist — Title» не должны давать разные строки в БД.
    """
    def norm(s):
        if s is None:
            return ''
        s = unicodedata.normalize('NFC', str(s))
        return ' '.join(s.strip().split()).casefold()

    return f"{norm(artist)}\x1f{norm(title)}"


class AudioCapture:
    """Захват системного аудио через WASAPI loopback"""
    
    def __init__(self, sample_rate=16000):
        self.sample_rate = sample_rate
        self.p = None
        self._loopback_device = None
        self._manual_device = False
        self._manual_device_name = None
        self._init_pyaudio()
    
    def _init_pyaudio(self):
        """Инициализирует PyAudio"""
        saved_name = self._manual_device_name if self._manual_device else None
        if self.p:
            try:
                self.p.terminate()
            except:
                pass
        self.p = pyaudio.PyAudio()
        if saved_name:
            for i in range(self.p.get_device_count()):
                try:
                    info = self.p.get_device_info_by_index(i)
                    if info.get('isLoopbackDevice', False) and info['name'] == saved_name:
                        self._loopback_device = info
                        logger.info(f"Restored manual loopback: {saved_name}")
                        return
                except Exception:
                    continue
            self._loopback_device = None
            logger.info(f"Manual device not available: {saved_name}, waiting...")
            return
        self._find_loopback_device()
    
    def _find_loopback_device(self):
        """Находит устройство loopback для захвата системного звука"""
        try:
            default_speakers = self.p.get_default_wasapi_loopback()
            if default_speakers:
                self._loopback_device = default_speakers
                logger.info(f"Found loopback: {default_speakers['name']}")
                return
        except Exception as e:
            logger.warning(f"get_default_wasapi_loopback failed: {e}")
        
        try:
            for i in range(self.p.get_device_count()):
                try:
                    device_info = self.p.get_device_info_by_index(i)
                    if device_info.get('isLoopbackDevice', False):
                        self._loopback_device = device_info
                        logger.info(f"Found loopback device: {device_info['name']}")
                        return
                except:
                    continue
        except Exception as e:
            logger.error(f"Device search failed: {e}")
        
        logger.error("No loopback device found!")

    def refresh_loopback_device(self):
        """Проверяет доступность устройства. В ручном режиме ищет только выбранное."""
        if self._manual_device:
            target_name = self._loopback_device['name'] if self._loopback_device else self._manual_device_name
            found = False
            try:
                for i in range(self.p.get_device_count()):
                    try:
                        info = self.p.get_device_info_by_index(i)
                        if info.get('isLoopbackDevice', False) and info['name'] == target_name:
                            self._loopback_device = info
                            found = True
                            break
                    except Exception:
                        continue
            except Exception:
                pass
            if not found:
                self._loopback_device = None
            return
        try:
            current_default = self.p.get_default_wasapi_loopback()
            if current_default:
                old_name = self._loopback_device['name'] if self._loopback_device else None
                new_name = current_default['name']
                if old_name != new_name:
                    self._loopback_device = current_default
                    logger.info(f"Loopback switched: {old_name} -> {new_name}")
        except Exception:
            self._init_pyaudio()

    def get_loopback_devices(self):
        """Возвращает список всех loopback-устройств: [(name, index, device_info), ...]"""
        devices = []
        try:
            for i in range(self.p.get_device_count()):
                try:
                    info = self.p.get_device_info_by_index(i)
                    if info.get('isLoopbackDevice', False):
                        devices.append((info['name'], int(info['index']), info))
                except Exception:
                    continue
        except Exception:
            pass
        return devices

    def set_loopback_device(self, device_name):
        """Устанавливает loopback-устройство по имени. None = авто (системный default)."""
        if device_name is None:
            self._manual_device = False
            self._manual_device_name = None
            self._find_loopback_device()
            logger.info(f"Loopback set to auto: {self._loopback_device['name'] if self._loopback_device else '?'}")
            return
        self._manual_device = True
        self._manual_device_name = device_name
        for name, idx, info in self.get_loopback_devices():
            if name == device_name:
                self._loopback_device = info
                logger.info(f"Loopback manually set: {name}")
                return
        self._loopback_device = None
        logger.warning(f"Loopback device not found (will wait): {device_name}")

    def get_current_loopback_name(self):
        """Возвращает имя текущего loopback-устройства"""
        if self._loopback_device:
            return self._loopback_device['name']
        return None

    def try_find_active_device(self):
        """Пробует все loopback-устройства и переключается на то, где есть звук."""
        import numpy as _np
        current_name = self.get_current_loopback_name()
        devices = self.get_loopback_devices()
        for name, idx, info in devices:
            if name == current_name:
                continue
            try:
                channels = max(int(info['maxInputChannels']), 1)
                rate = int(info['defaultSampleRate'])
                chunk = 1024
                stream = self.p.open(
                    format=pyaudio.paInt16, channels=channels,
                    rate=rate, input=True, input_device_index=idx,
                    frames_per_buffer=chunk
                )
                frames = []
                for _ in range(int(rate * 2 / chunk)):
                    frames.append(stream.read(chunk, exception_on_overflow=False))
                stream.stop_stream()
                stream.close()
                audio = _np.frombuffer(b''.join(frames), dtype=_np.int16).astype(_np.float32) / 32768.0
                level = _np.abs(audio).mean()
                if level > 0.005:
                    self._loopback_device = info
                    logger.info(f"Auto-switched loopback to active device: {name} (level={level:.4f})")
                    return True
            except Exception:
                continue
        return False
    
    def capture_audio(self, duration_seconds=6, abort_event=None):
        """Захватывает аудио заданной длительности. abort_event — прервать между чанками."""
        if not self._loopback_device:
            self._init_pyaudio()
            if not self._loopback_device:
                raise RuntimeError("No loopback device found")
        
        device_index = int(self._loopback_device['index'])
        channels = int(self._loopback_device['maxInputChannels'])
        device_rate = int(self._loopback_device['defaultSampleRate'])
        
        if channels < 1:
            channels = 2
        
        chunk_size = 1024
        num_chunks = int(device_rate * duration_seconds / chunk_size)
        frames = []

        for attempt in range(2):
            stream = None
            try:
                if abort_event is not None and abort_event.is_set():
                    raise CaptureAborted()
                stream = self.p.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=device_rate,
                    input=True,
                    input_device_index=device_index,
                    frames_per_buffer=chunk_size,
                )
                frames = []
                for _ in range(num_chunks):
                    if abort_event is not None and abort_event.is_set():
                        raise CaptureAborted()
                    try:
                        data = stream.read(chunk_size, exception_on_overflow=False)
                        frames.append(data)
                    except Exception as e:
                        logger.warning(f"Read error: {e}")
                        break
                break
            except OSError as e:
                if getattr(e, "errno", None) == -9992 and attempt == 0:
                    logger.warning(
                        "Stream open -9992 (Insufficient memory), retrying after delay…"
                    )
                    time.sleep(0.65)
                    try:
                        self._init_pyaudio()
                    except Exception:
                        pass
                    continue
                logger.error(f"Stream error: {e}")
                self._init_pyaudio()
                raise
            except Exception as e:
                logger.error(f"Stream error: {e}")
                self._init_pyaudio()
                raise
            finally:
                if stream:
                    try:
                        stream.stop_stream()
                    except Exception:
                        pass
                    try:
                        stream.close()
                    except Exception:
                        pass

        if not frames:
            raise RuntimeError("No audio captured")
        
        # Конвертируем в numpy array
        audio_data = np.frombuffer(b''.join(frames), dtype=np.int16).astype(np.float32)
        audio_data = audio_data / 32768.0
        
        if channels > 1:
            audio_data = audio_data[::channels]
        
        if device_rate != self.sample_rate:
            ratio = self.sample_rate / device_rate
            new_length = int(len(audio_data) * ratio)
            if new_length > 0:
                indices = np.linspace(0, len(audio_data) - 1, new_length).astype(int)
                audio_data = audio_data[indices]
        
        return audio_data
    
    def audio_to_wav_bytes(self, audio_data):
        """Конвертирует numpy array в WAV bytes"""
        audio_data = np.clip(audio_data, -1.0, 1.0)
        audio_int16 = (audio_data * 32767).astype(np.int16)
        
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.sample_rate)
            wav_file.writeframes(audio_int16.tobytes())
        
        buffer.seek(0)
        return buffer.read()
    
    def close(self):
        """Закрывает PyAudio"""
        if self.p:
            try:
                self.p.terminate()
            except:
                pass
            self.p = None


class MusicDatabase:
    """База данных и Excel экспорт для распознанных треков"""
    
    EXCEL_FILE = "recognized_tracks.xlsx"
    
    def __init__(self, db_path="recognized_tracks.db"):
        self.db_path = db_path
        self._needs_excel_rebuild = False
        self._init_database()
        self._maybe_vacuum()
        if self._needs_excel_rebuild:
            self._rebuild_excel()
        self._init_excel()

    def _connect(self):
        """SQLite с WAL и busy_timeout — меньше блокировок при GUI + фоне."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        try:
            conn.execute("PRAGMA busy_timeout=5000")
        except Exception:
            pass
        try:
            conn.execute("PRAGMA synchronous=NORMAL")
        except Exception:
            pass
        return conn

    def _maybe_vacuum(self):
        """Периодический VACUUM SQLite (раз в N запусков приложения)."""
        try:
            state = {}
            if os.path.isfile(_APP_STATE_PATH):
                with open(_APP_STATE_PATH, "r", encoding="utf-8") as f:
                    state = json.load(f)
            n = int(state.get("launch_count", 0)) + 1
            state["launch_count"] = n
            with open(_APP_STATE_PATH, "w", encoding="utf-8") as f:
                json.dump(state, f)
            if n % _VACUUM_EVERY_LAUNCHES == 0:
                conn = self._connect()
                conn.execute("VACUUM")
                conn.close()
                logger.info("SQLite VACUUM completed (launch count %s)", n)
        except Exception as e:
            logger.warning("VACUUM skipped: %s", e)
    
    def _init_database(self):
        """Создает таблицу если не существует"""
        conn = self._connect()
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                album TEXT,
                spotify_url TEXT,
                soundcloud_url TEXT,
                youtube_music_url TEXT,
                monochrome_url TEXT,
                recognized_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Миграция для существующих баз: добавляем колонку, если ее еще нет.
        cursor.execute("PRAGMA table_info(tracks)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        if "monochrome_url" not in existing_columns:
            cursor.execute("ALTER TABLE tracks ADD COLUMN monochrome_url TEXT")

        if "dedupe_key" not in existing_columns:
            logger.info("DB migration: dedupe_key column — backfill and merge duplicate rows")
            if os.path.isfile(self.db_path) and os.path.getsize(self.db_path) > 0:
                backup_dir = os.path.join(_BASE_DIR, "backups")
                os.makedirs(backup_dir, exist_ok=True)
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                shutil.copy2(
                    self.db_path,
                    os.path.join(backup_dir, f"recognized_tracks_{ts}.db"),
                )
                logger.info("Backup saved to backups/ before dedupe migration")
            cursor.execute("ALTER TABLE tracks ADD COLUMN dedupe_key TEXT")
            cursor.execute("SELECT id, title, artist FROM tracks")
            for row in cursor.fetchall():
                tid, title, artist = row
                dk = compute_track_dedupe_key(title, artist)
                cursor.execute(
                    "UPDATE tracks SET dedupe_key = ? WHERE id = ?",
                    (dk, tid),
                )
            cursor.execute(
                """
                SELECT dedupe_key, MIN(id) AS keep_id
                FROM tracks
                GROUP BY dedupe_key
                HAVING COUNT(*) > 1
                """
            )
            dup_groups = cursor.fetchall()
            removed = 0
            for dk, keep_id in dup_groups:
                cursor.execute(
                    "DELETE FROM tracks WHERE dedupe_key = ? AND id != ?",
                    (dk, keep_id),
                )
                removed += cursor.rowcount
            if removed:
                logger.info("DB migration: removed %s duplicate track row(s)", removed)
                self._needs_excel_rebuild = True
            cursor.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_tracks_dedupe_key ON tracks(dedupe_key)"
            )
        else:
            cursor.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_tracks_dedupe_key ON tracks(dedupe_key)"
            )
        
        cursor.execute("PRAGMA table_info(tracks)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        if "cover_art_url" not in existing_columns:
            cursor.execute("ALTER TABLE tracks ADD COLUMN cover_art_url TEXT")

        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_track_artist 
            ON tracks(title, artist)
        ''')
        
        conn.commit()
        conn.close()
    
    def _init_excel(self):
        """Инициализирует Excel файл с заголовками"""
        if os.path.exists(self.EXCEL_FILE):
            return
        
        wb = Workbook()
        ws = wb.active
        ws.title = "Tracks"
        
        headers = ["#", "Artist", "Title", "YouTube Music", "Monochrome", "Date/Time"]
        
        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="1DB954", end_color="1DB954", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border
        
        ws.column_dimensions['A'].width = 6
        ws.column_dimensions['B'].width = 30
        ws.column_dimensions['C'].width = 40
        ws.column_dimensions['D'].width = 60
        ws.column_dimensions['E'].width = 60
        ws.column_dimensions['F'].width = 20
        
        ws.freeze_panes = 'A2'
        
        wb.save(self.EXCEL_FILE)
    
    def _add_to_excel(self, track_info, track_id):
        """Добавляет трек в Excel файл"""
        try:
            wb = load_workbook(self.EXCEL_FILE)
            ws = wb.active
            
            next_row = ws.max_row + 1
            
            data_alignment = Alignment(vertical="center", wrap_text=True)
            link_font = Font(color="0563C1", underline="single")
            thin_border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            
            row_data = [
                track_id,
                track_info.get('artist', 'Unknown'),
                track_info.get('title', 'Unknown'),
                track_info.get('youtube_music_url', ''),
                track_info.get('monochrome_url', ''),
                datetime.now().strftime("%d.%m.%Y %H:%M:%S")
            ]
            
            for col, value in enumerate(row_data, 1):
                cell = ws.cell(row=next_row, column=col, value=value)
                cell.alignment = data_alignment
                cell.border = thin_border
                
                if col in (4, 5) and value:
                    cell.hyperlink = value
                    cell.font = link_font
            
            if next_row % 2 == 0:
                row_fill = PatternFill(start_color="F0F0F0", end_color="F0F0F0", fill_type="solid")
                for col in range(1, 7):
                    ws.cell(row=next_row, column=col).fill = row_fill
            
            wb.save(self.EXCEL_FILE)
            
        except Exception as e:
            logger.error(f"Excel write error: {e}")
    
    def add_track(self, track_info):
        """Добавляет трек в базу данных и Excel (если уникальный)"""
        # Убедимся что таблица существует (на случай если база была удалена)
        self._init_database()
        self._init_excel()
        
        conn = self._connect()
        cursor = conn.cursor()
        
        dedupe_key = compute_track_dedupe_key(
            track_info.get('title', ''),
            track_info.get('artist', ''),
        )
        cursor.execute(
            "SELECT id FROM tracks WHERE dedupe_key = ?",
            (dedupe_key,),
        )
        
        existing = cursor.fetchone()
        if existing:
            conn.close()
            return False, existing[0]
        
        cursor.execute('''
            INSERT INTO tracks (
                title, artist, album, spotify_url, soundcloud_url, youtube_music_url, monochrome_url, dedupe_key, cover_art_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            track_info.get('title', 'Unknown'),
            track_info.get('artist', 'Unknown'),
            track_info.get('album', ''),
            track_info.get('spotify_url', ''),
            track_info.get('soundcloud_url', ''),
            track_info.get('youtube_music_url', ''),
            track_info.get('monochrome_url', ''),
            dedupe_key,
            track_info.get('cover_art_url', '') or '',
        ))
        
        track_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        self._add_to_excel(track_info, track_id)
        
        return True, track_id
    
    def get_all_tracks(self, limit=100):
        """Получает все распознанные треки"""
        conn = self._connect()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, title, artist, album, spotify_url, soundcloud_url, 
                   youtube_music_url, monochrome_url, cover_art_url, recognized_at
            FROM tracks 
            ORDER BY recognized_at DESC 
            LIMIT ?
        ''', (limit,))
        
        tracks = cursor.fetchall()
        conn.close()
        
        return tracks
    
    def get_random_tracks(self, limit=10):
        """Возвращает случайные треки (id, title, artist, ...)"""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, title, artist, album, spotify_url, soundcloud_url, 
                   youtube_music_url, monochrome_url, cover_art_url, recognized_at
            FROM tracks 
            ORDER BY RANDOM()
            LIMIT ?
        ''', (limit,))
        tracks = cursor.fetchall()
        conn.close()
        return tracks

    def get_track_count(self):
        """Возвращает количество уникальных треков"""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) FROM tracks')
        count = cursor.fetchone()[0]
        conn.close()
        return count

    def search_tracks(self, query, limit=100):
        """Поиск по названию и исполнителю (подстрока, без учёта регистра)."""
        q = (query or "").strip()
        if not q:
            return self.get_all_tracks(limit=limit)
        needle = q.lower()
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, title, artist, album, spotify_url, soundcloud_url,
                   youtube_music_url, monochrome_url, cover_art_url, recognized_at
            FROM tracks
            WHERE INSTR(LOWER(title), ?) > 0 OR INSTR(LOWER(artist), ?) > 0
            ORDER BY recognized_at DESC
            LIMIT ?
            """,
            (needle, needle, limit),
        )
        rows = cursor.fetchall()
        conn.close()
        return rows

    def export_csv(self, path):
        """Экспорт всех треков в CSV (UTF-8 с BOM для Excel)."""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, title, artist, album, spotify_url, soundcloud_url,
                   youtube_music_url, monochrome_url, cover_art_url, recognized_at
            FROM tracks ORDER BY recognized_at DESC
            """
        )
        rows = cursor.fetchall()
        conn.close()
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "id",
                    "title",
                    "artist",
                    "album",
                    "spotify_url",
                    "soundcloud_url",
                    "youtube_music_url",
                    "monochrome_url",
                    "cover_art_url",
                    "recognized_at",
                ]
            )
            w.writerows(rows)
        return len(rows)

    def export_json(self, path):
        """Экспорт всех треков в JSON."""
        conn = self._connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, title, artist, album, spotify_url, soundcloud_url,
                   youtube_music_url, monochrome_url, cover_art_url, recognized_at
            FROM tracks ORDER BY recognized_at DESC
            """
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        return len(rows)

    def export_m3u(self, path):
        """Плейлист M3U: ссылки на YouTube Music / Monochrome поиск."""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT artist, title, youtube_music_url, monochrome_url
            FROM tracks ORDER BY recognized_at ASC
            """
        )
        rows = cursor.fetchall()
        conn.close()
        n = 0
        with open(path, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for artist, title, yt, mono in rows:
                n += 1
                line = f"{artist} — {title}".strip(" —")
                if not line:
                    line = "Unknown"
                f.write(f"#EXTINF:-1,{line}\n")
                url = (yt or mono or "").strip()
                if url:
                    f.write(url + "\n")
                else:
                    f.write(f"# {line}\n")
        return n

    def delete_track(self, title, artist):
        """Удаляет трек. Возвращает (ok, snapshot) для отмены."""
        conn = self._connect()
        cursor = conn.cursor()
        dk = compute_track_dedupe_key(title, artist)
        cursor.execute(
            """
            SELECT id, title, artist, album, spotify_url, soundcloud_url,
                   youtube_music_url, monochrome_url, dedupe_key, cover_art_url, recognized_at
            FROM tracks WHERE dedupe_key = ?
            """,
            (dk,),
        )
        row = cursor.fetchone()
        if not row:
            conn.close()
            return False, None
        cursor.execute("DELETE FROM tracks WHERE dedupe_key = ?", (dk,))
        conn.commit()
        conn.close()
        snap = {
            "id": row[0],
            "title": row[1],
            "artist": row[2],
            "album": row[3] or "",
            "spotify_url": row[4] or "",
            "soundcloud_url": row[5] or "",
            "youtube_music_url": row[6] or "",
            "monochrome_url": row[7] or "",
            "dedupe_key": row[8],
            "cover_art_url": row[9] or "",
            "recognized_at": row[10],
        }
        self._rebuild_excel()
        return True, snap

    def restore_track(self, snap):
        """Восстановить строку после delete_track (один последний снимок)."""
        if not snap:
            return False
        self._init_database()
        conn = self._connect()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO tracks (
                    id, title, artist, album, spotify_url, soundcloud_url,
                    youtube_music_url, monochrome_url, dedupe_key, cover_art_url, recognized_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap["id"],
                    snap["title"],
                    snap["artist"],
                    snap["album"],
                    snap["spotify_url"],
                    snap["soundcloud_url"],
                    snap["youtube_music_url"],
                    snap["monochrome_url"],
                    snap["dedupe_key"],
                    snap.get("cover_art_url", ""),
                    snap["recognized_at"],
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            return False
        conn.close()
        self._rebuild_excel()
        return True
    
    def _rebuild_excel(self):
        """Перестраивает Excel файл из базы данных"""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            
            wb = Workbook()
            ws = wb.active
            ws.title = "Recognized Tracks"
            
            # Заголовки
            headers = ["#", "Исполнитель", "Название", "YouTube Music", "Monochrome", "Дата/Время"]
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
            header_alignment = Alignment(horizontal="center", vertical="center")
            
            ws.column_dimensions['A'].width = 6
            ws.column_dimensions['B'].width = 30
            ws.column_dimensions['C'].width = 40
            ws.column_dimensions['D'].width = 50
            ws.column_dimensions['E'].width = 50
            ws.column_dimensions['F'].width = 20
            
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_alignment
            
            # Данные из базы
            conn = self._connect()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, artist, title, youtube_music_url, monochrome_url, recognized_at
                FROM tracks ORDER BY id
            ''')
            tracks = cursor.fetchall()
            conn.close()
            
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )
            data_alignment = Alignment(vertical="center", wrap_text=True)
            link_font = Font(color="0563C1", underline="single")
            
            for row_idx, track in enumerate(tracks, 2):
                track_id, artist, title, yt_url, monochrome_url, recognized_at = track
                row_data = [row_idx - 1, artist, title, yt_url or '', monochrome_url or '', recognized_at or '']
                
                for col, value in enumerate(row_data, 1):
                    cell = ws.cell(row=row_idx, column=col, value=value)
                    cell.alignment = data_alignment
                    cell.border = thin_border
                    
                    if col in (4, 5) and value:
                        cell.hyperlink = value
                        cell.font = link_font
                
                if row_idx % 2 == 0:
                    row_fill = PatternFill(start_color="F0F0F0", end_color="F0F0F0", fill_type="solid")
                    for col in range(1, 7):
                        ws.cell(row=row_idx, column=col).fill = row_fill
            
            wb.save(self.EXCEL_FILE)
            
        except Exception as e:
            logger.error(f"Excel rebuild error: {e}")


class MusicRecognizer:
    """Распознавание: Shazam (основной), опционально AudD как запасной канал."""

    RECOGNITION_INTERVAL = 20
    INTERVAL_SAME_TRACK = 45
    SILENCE_RECOVERY_THRESHOLD = 6
    FINGERPRINT_SIMILARITY_TOL = 0.12

    def __init__(self, callback=None, api_token=None, status_callback=None):
        self.audio_capture = AudioCapture()
        self.database = MusicDatabase()
        self.callback = callback
        self.status_callback = status_callback
        self.is_running = False
        self._thread = None
        self.api_token = api_token
        self._http_session = None
        self._last_audio_fingerprint = None
        self.pending_track = None
        self.pending_track_info = None
        self.last_confirmed_track = None
        self.last_audio_level = 0.0
        self.last_non_silent_ts = time.time()
        self.silence_streak = 0
        self._capture_abort = threading.Event()
        self.reload_settings()

    def reload_settings(self):
        """Перечитать settings.json (интервалы, AudD, Last.fm)."""
        self._settings = _load_settings_dict()
        env_audd = os.environ.get("AUDD_TOKEN", "").strip()
        self.audd_token = (
            (self.api_token or "").strip()
            or (self._settings.get("audd_token") or "").strip()
            or env_audd
        )
        self.RECOGNITION_INTERVAL = int(self._settings.get("interval", 20))
        self.INTERVAL_SAME_TRACK = int(self._settings.get("interval_same_track", 45))
        self.audd_daily_limit = int(self._settings.get("audd_daily_limit", 100))
        self.capture_duration_seconds = max(
            3, min(20, int(self._settings.get("capture_duration_seconds", 6)))
        )

    def _ensure_http_session(self):
        """Один Session с пулом и ретраями для AudD (меньше обрывов на сети)."""
        if self._http_session is not None:
            return self._http_session
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        s = requests.Session()
        retry = Retry(
            total=3,
            connect=3,
            read=3,
            backoff_factor=0.4,
            status_forcelist=(429, 502, 503, 504),
            allowed_methods=frozenset(["POST", "GET"]),
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        self._http_session = s
        return s

    def _notify_status(self, message):
        """Опциональный колбэк фазы (из фона — в GUI маршалить через root.after)."""
        if not message or not self.status_callback:
            return
        try:
            self.status_callback(message)
        except Exception:
            pass

    @staticmethod
    def compute_audio_hash(audio_data):
        """Отпечаток: 20 сегментов, mean + std по каждому (устойчивее к шуму)."""
        if len(audio_data) < 1000:
            return None
        n = 20
        segment_size = len(audio_data) // n
        fingerprint = []
        for i in range(n):
            segment = audio_data[i * segment_size : (i + 1) * segment_size]
            m = float(np.abs(segment).mean())
            s = float(np.std(segment)) if len(segment) > 1 else 0.0
            fingerprint.append(int(m * 1000))
            fingerprint.append(int(s * 1000))
        return tuple(fingerprint)

    @classmethod
    def _fingerprints_similar(cls, a, b, tol=None):
        if not a or not b or len(a) != len(b):
            return False
        tol = tol if tol is not None else cls.FINGERPRINT_SIMILARITY_TOL
        s = 0.0
        for x, y in zip(a, b):
            m = max(abs(x), abs(y), 1)
            s += abs(x - y) / m
        return (s / len(a)) < tol
    
    @staticmethod
    def generate_music_urls(artist, title):
        """Генерирует ссылки на музыкальные сервисы"""
        search_query = f"{artist} {title}"
        encoded_query = quote(search_query)
        
        return {
            'monochrome_url': f"https://monochrome.tf/search/{encoded_query}",
            'spotify_url': f"https://open.spotify.com/search/{encoded_query}",
            'soundcloud_url': f"https://soundcloud.com/search?q={encoded_query}",
            'youtube_music_url': f"https://music.youtube.com/search?q={encoded_query}",
        }
    
    def _ensure_pydub_ffmpeg(self):
        import shutil
        from pydub import AudioSegment

        ffmpeg_path = shutil.which("ffmpeg")
        ffprobe_path = shutil.which("ffprobe")
        if not ffmpeg_path:
            try:
                import imageio_ffmpeg

                ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
                ffprobe_path = ffprobe_path or ffmpeg_path
            except Exception:
                ffmpeg_path = None
        if ffmpeg_path:
            AudioSegment.converter = ffmpeg_path
            AudioSegment.ffmpeg = ffmpeg_path
            if ffprobe_path:
                AudioSegment.ffprobe = ffprobe_path
            ffmpeg_dir = os.path.dirname(ffmpeg_path)
            if ffmpeg_dir and ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

    def _recognize_shazam(self, audio_bytes):
        from pydub import AudioSegment
        from ShazamAPI import Shazam

        self._ensure_pydub_ffmpeg()

        try:
            logger.info("Sending to Shazam (%s bytes)...", len(audio_bytes))

            class _WavShazam(Shazam):
                def normalizateAudioData(self, songData):
                    audio = AudioSegment.from_wav(io.BytesIO(songData))
                    audio = audio.set_sample_width(2)
                    audio = audio.set_frame_rate(16000)
                    audio = audio.set_channels(1)
                    return audio

            shazam = _WavShazam(audio_bytes)
            recognize_generator = shazam.recognizeSong()
            result = next(recognize_generator, None)

            if result and len(result) > 1:
                track_data = result[1]
                if "track" in track_data:
                    track = track_data["track"]
                    artist = track.get("subtitle", "Unknown")
                    title = track.get("title", "Unknown")
                    album, cover = parse_shazam_track_meta(track)
                    logger.info("Shazam found: %s - %s", artist, title)
                    urls = self.generate_music_urls(artist, title)
                    return {
                        "title": title,
                        "artist": artist,
                        "album": album,
                        "cover_art_url": cover,
                        "monochrome_url": urls["monochrome_url"],
                        "spotify_url": urls["spotify_url"],
                        "soundcloud_url": urls["soundcloud_url"],
                        "youtube_music_url": urls["youtube_music_url"],
                    }
            logger.info("Shazam: No match")
            return None
        except StopIteration:
            logger.info("Shazam: No match")
            return None
        except Exception as e:
            logger.error("Shazam error: %s", e)
            return None

    def _recognize_audd(self, audio_bytes):
        """Запасной канал: https://docs.audd.io/ (нужен токен, лимит запросов)."""
        if not self.audd_token:
            return None
        try:
            files = {"file": ("capture.wav", audio_bytes, "audio/wav")}
            data = {"api_token": self.audd_token}
            r = self._ensure_http_session().post(
                "https://api.audd.io/", files=files, data=data, timeout=45
            )
            j = r.json()
            if j.get("status") == "success" and j.get("result"):
                res = j["result"]
                artist = res.get("artist") or "Unknown"
                title = res.get("title") or "Unknown"
                logger.info("AudD found: %s - %s", artist, title)
                events_logger.info("AudD match: %s - %s", artist, title)
                urls = self.generate_music_urls(artist, title)
                cover_audd = ""
                try:
                    sp = res.get("spotify") or {}
                    if isinstance(sp, dict):
                        imgs = (sp.get("album") or {}).get("images") or []
                        if imgs and isinstance(imgs[0], dict):
                            cover_audd = imgs[0].get("url") or ""
                except Exception:
                    pass
                return {
                    "title": title,
                    "artist": artist,
                    "album": res.get("album") or "",
                    "cover_art_url": cover_audd,
                    "monochrome_url": urls["monochrome_url"],
                    "spotify_url": urls["spotify_url"],
                    "soundcloud_url": urls["soundcloud_url"],
                    "youtube_music_url": urls["youtube_music_url"],
                }
            if j.get("error"):
                logger.warning("AudD: %s", j.get("error", {}).get("message", j))
        except Exception as e:
            logger.error("AudD error: %s", e)
        return None

    def recognize_audio(self, audio_bytes):
        """Сначала Shazam, при неудаче — AudD (если задан токен и лимит)."""
        track = self._recognize_shazam(audio_bytes)
        if track:
            return track
        if self.audd_token and _audd_can_use(self._settings):
            logger.info("Shazam miss — trying AudD fallback")
            t = self._recognize_audd(audio_bytes)
            if t:
                _audd_record_call()
            return t
        if self.audd_token and not _audd_can_use(self._settings):
            logger.warning("AudD daily limit reached — skip fallback")
        return None

    def run_health_check(self):
        """2 с уровня сигнала + фрагмент для теста распознавания."""
        out = {"signal_ok": False, "level_2s": 0.0, "recognize_ok": False}
        cap_sec = max(6, getattr(self, "capture_duration_seconds", 6))
        try:
            a2 = self.audio_capture.capture_audio(
                duration_seconds=2, abort_event=self._capture_abort
            )
            lv = float(np.abs(a2).mean())
            out["level_2s"] = lv
            out["signal_ok"] = lv >= 0.005
            if not out["signal_ok"]:
                return out
            a6 = self.audio_capture.capture_audio(
                duration_seconds=cap_sec, abort_event=self._capture_abort
            )
            wb = self.audio_capture.audio_to_wav_bytes(a6)
            t = self.recognize_audio(wb)
            out["recognize_ok"] = t is not None
            if t:
                out["sample_track"] = f"{t.get('artist')} — {t.get('title')}"
        except CaptureAborted:
            out["error"] = "Остановлено"
        except Exception as e:
            out["error"] = str(e)
        return out
    
    def clear_pending(self):
        """Сброс pending (вызывается из GUI при закрытии или ручном подтверждении)"""
        self.pending_track = None
        self.pending_track_info = None

    def force_confirm_track(self, track_info):
        """Ручное подтверждение из GUI — запоминаем трек, чтобы не показывать pending снова"""
        self.last_confirmed_track = compute_track_dedupe_key(
            track_info["title"], track_info["artist"]
        )
        self.pending_track = None
        self.pending_track_info = None

    def _recognition_loop(self):
        """Основной цикл распознавания"""
        self.pending_track = None
        self.pending_track_info = None
        silence_count = 0
        
        while self.is_running:
            try:
                self.audio_capture.refresh_loopback_device()
                if not self.audio_capture._loopback_device:
                    if self.audio_capture._manual_device:
                        logger.info(f"Waiting for device: {self.audio_capture._manual_device_name}")
                    self._interruptible_sleep(5)
                    continue
                logger.info("Capturing audio...")
                self._notify_status("Захват аудио…")
                audio_data = self.audio_capture.capture_audio(
                    duration_seconds=self.capture_duration_seconds,
                    abort_event=self._capture_abort,
                )

                audio_level = np.abs(audio_data).mean()
                self.last_audio_level = float(audio_level)
                logger.info(f"Audio level: {audio_level:.4f}")
                
                # Пропускаем только реальную тишину (порог 0.005 ≈ 0.5% от полной шкалы)
                if audio_level < 0.005:
                    logger.info("Silence/low volume, skipping...")
                    self._last_audio_fingerprint = None
                    silence_count += 1
                    self.silence_streak = silence_count
                    self.pending_track = None
                    if silence_count >= 3 and not self.audio_capture._manual_device:
                        logger.info("Multiple silence detections, scanning other loopback devices...")
                        if self.audio_capture.try_find_active_device():
                            silence_count = 0
                            self.silence_streak = 0
                    if silence_count >= self.SILENCE_RECOVERY_THRESHOLD:
                        logger.warning("Silence persists, reinitializing audio capture...")
                        try:
                            self.audio_capture.close()
                        except Exception:
                            pass
                        # Полная пересборка AudioCapture надёжнее лечит залипания WASAPI/BT.
                        self.audio_capture = AudioCapture()
                        if self.callback:
                            self.callback(
                                None,
                                is_new=False,
                                is_pending=False,
                                clear_pending=True
                            )
                        silence_count = 0
                        self.silence_streak = 0
                    self._interruptible_sleep(5)
                    continue
                
                silence_count = 0
                self.silence_streak = 0
                self.last_non_silent_ts = time.time()

                fp = self.compute_audio_hash(audio_data)
                skip_by_fp = (
                    fp is not None
                    and self._last_audio_fingerprint is not None
                    and self._fingerprints_similar(fp, self._last_audio_fingerprint)
                    and self.last_confirmed_track
                    and not self.pending_track
                )
                self._last_audio_fingerprint = fp

                if skip_by_fp:
                    logger.debug(
                        "Similar audio fingerprint — skip API (same track segment)"
                    )
                    events_logger.info("skip recognition: stable audio fingerprint")
                    self._interruptible_sleep(self.INTERVAL_SAME_TRACK)
                    continue

                wav_bytes = self.audio_capture.audio_to_wav_bytes(audio_data)

                logger.info("Recognizing...")
                self._notify_status("Распознавание…")
                track_info = self.recognize_audio(wav_bytes)

                sleep_next = self.RECOGNITION_INTERVAL

                if track_info:
                    track_key = compute_track_dedupe_key(
                        track_info["title"], track_info["artist"]
                    )
                    
                    # Уже подтверждённый трек продолжает играть (в т.ч. вручную подтверждённый)
                    if track_key == self.last_confirmed_track:
                        logger.info(f"Same track still playing: {track_key}")
                        self.pending_track = None
                        sleep_next = self.INTERVAL_SAME_TRACK

                    # Кандидат подтвердился (распознался 2 раза подряд)
                    elif track_key == self.pending_track:
                        logger.info(f"CONFIRMED: {track_key}")
                        is_new, track_id = self.database.add_track(self.pending_track_info)
                        self.last_confirmed_track = track_key
                        self.pending_track = None
                        self.pending_track_info = None
                        
                        if is_new:
                            logger.info(
                                f"NEW #{track_id}: {track_info['artist']} - {track_info['title']}"
                            )
                            events_logger.info(
                                "NEW #%s: %s - %s",
                                track_id,
                                track_info["artist"],
                                track_info["title"],
                            )
                            threading.Thread(
                                target=lambda: try_lastfm_scrobble(
                                    track_info, self._settings
                                ),
                                daemon=True,
                                name="lastfm-scrobble",
                            ).start()
                        else:
                            logger.info(
                                f"Already in DB: {track_info['artist']} - {track_info['title']}"
                            )

                        if self.callback:
                            self.callback(
                                track_info,
                                is_new=is_new,
                                is_pending=False,
                                track_id=track_id,
                            )

                    # Новый кандидат — ждём подтверждения
                    else:
                        logger.info(f"PENDING (need confirm): {track_key}")
                        self.pending_track = track_key
                        self.pending_track_info = track_info
                        # Показываем pending в UI
                        if self.callback:
                            self.callback(track_info, is_new=False, is_pending=True)
                else:
                    logger.info("Track not recognized")
                    if self.pending_track:
                        # Убираем pending из UI
                        if self.callback:
                            self.callback(None, is_new=False, is_pending=False, clear_pending=True)
                    self.pending_track = None
                    self.pending_track_info = None

                self._interruptible_sleep(sleep_next)

            except CaptureAborted:
                logger.info("Capture aborted (stop)")
                break
            except Exception as e:
                logger.error(f"Loop error: {e}", exc_info=True)
                self._interruptible_sleep(5)
    
    def start(self):
        """Запускает распознавание в фоновом потоке"""
        if self.is_running:
            return
        
        self._capture_abort.clear()
        self.is_running = True
        self._thread = threading.Thread(target=self._recognition_loop, daemon=True)
        self._thread.start()
        logger.info("Music Recognizer started!")
    
    def _interruptible_sleep(self, seconds):
        """Sleep that can be interrupted by stop()"""
        end = time.time() + seconds
        while time.time() < end and self.is_running:
            time.sleep(0.3)

    def stop(self):
        """Останавливает распознавание"""
        self.is_running = False
        self._capture_abort.set()
        if self._thread:
            self._thread.join(timeout=8)
        self._capture_abort.clear()
        logger.info("Music Recognizer stopped")
    
    def recognize_once(self):
        """Однократное распознавание"""
        logger.info("recognize_once: Capturing audio...")
        try:
            audio_data = self.audio_capture.capture_audio(
                duration_seconds=self.capture_duration_seconds,
                abort_event=self._capture_abort,
            )
        except CaptureAborted:
            logger.info("recognize_once: capture aborted")
            return None

        audio_level = np.abs(audio_data).mean()
        logger.info(f"recognize_once: Audio level = {audio_level:.4f}")
        
        wav_bytes = self.audio_capture.audio_to_wav_bytes(audio_data)
        logger.info(f"recognize_once: WAV size = {len(wav_bytes)} bytes")
        
        try:
            logger.info("recognize_once: Calling recognize_audio...")
            result = self.recognize_audio(wav_bytes)
            if result:
                logger.info(f"recognize_once: Found - {result['artist']} - {result['title']}")
            else:
                logger.info("recognize_once: Not recognized")
            return result
        except Exception as e:
            logger.error(f"recognize_once: Error - {e}", exc_info=True)
            return None
    
    def close(self):
        """Закрывает ресурсы"""
        self.stop()
        self.audio_capture.close()
        if self._http_session is not None:
            try:
                self._http_session.close()
            except Exception:
                pass
            self._http_session = None


def main():
    """Консольный режим"""
    print("=" * 60)
    print("  Music Recognizer")
    print("  Tracks are saved to recognized_tracks.xlsx")
    print("=" * 60)
    print("\nCommands: r=recognize, s=start, p=stop, l=list, o=open, q=quit")
    print("=" * 60)
    
    def on_track_recognized(track_info, is_new, **kwargs):
        status = "[NEW]" if is_new else "[DUP]"
        print(f"\n{status}: {track_info['artist']} - {track_info['title']}")
    
    recognizer = MusicRecognizer(callback=on_track_recognized)
    
    try:
        while True:
            cmd = input("\n> ").strip().lower()
            
            if cmd == 'q':
                break
            elif cmd == 'r':
                print("[...] Capturing audio (6 sec)...")
                result = recognizer.recognize_once()
                if result:
                    is_new, _ = recognizer.database.add_track(result)
                    on_track_recognized(result, is_new=is_new)
                else:
                    print("[---] Track not recognized")
            elif cmd == 's':
                recognizer.start()
            elif cmd == 'p':
                recognizer.stop()
            elif cmd == 'l':
                tracks = recognizer.database.get_all_tracks(limit=10)
                if tracks:
                    for t in tracks:
                        print(f"  #{t[0]}: {t[2]} - {t[1]}")
                else:
                    print("Empty")
            elif cmd == 'o':
                os.startfile(os.path.abspath(recognizer.database.EXCEL_FILE))
    
    except KeyboardInterrupt:
        pass
    finally:
        recognizer.close()


if __name__ == "__main__":
    main()
