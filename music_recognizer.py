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
import subprocess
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

# Логирование в файл
import logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('recognizer.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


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
    
    def capture_audio(self, duration_seconds=6):
        """Захватывает аудио заданной длительности"""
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
        frames = []
        stream = None
        
        try:
            stream = self.p.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=device_rate,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=chunk_size
            )
            
            num_chunks = int(device_rate * duration_seconds / chunk_size)
            for _ in range(num_chunks):
                try:
                    data = stream.read(chunk_size, exception_on_overflow=False)
                    frames.append(data)
                except Exception as e:
                    logger.warning(f"Read error: {e}")
                    break
                    
        except Exception as e:
            logger.error(f"Stream error: {e}")
            # Переинициализируем PyAudio
            self._init_pyaudio()
            raise
            
        finally:
            if stream:
                try:
                    stream.stop_stream()
                except:
                    pass
                try:
                    stream.close()
                except:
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
        self._init_database()
        self._init_excel()
    
    def _init_database(self):
        """Создает таблицу если не существует"""
        conn = sqlite3.connect(self.db_path)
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
                recognized_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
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
        
        headers = ["#", "Artist", "Title", "YouTube Music", "Date/Time"]
        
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
        ws.column_dimensions['E'].width = 20
        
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
                datetime.now().strftime("%d.%m.%Y %H:%M:%S")
            ]
            
            for col, value in enumerate(row_data, 1):
                cell = ws.cell(row=next_row, column=col, value=value)
                cell.alignment = data_alignment
                cell.border = thin_border
                
                if col == 4 and value:
                    cell.hyperlink = value
                    cell.font = link_font
            
            if next_row % 2 == 0:
                row_fill = PatternFill(start_color="F0F0F0", end_color="F0F0F0", fill_type="solid")
                for col in range(1, 6):
                    ws.cell(row=next_row, column=col).fill = row_fill
            
            wb.save(self.EXCEL_FILE)
            
        except Exception as e:
            logger.error(f"Excel write error: {e}")
    
    def add_track(self, track_info):
        """Добавляет трек в базу данных и Excel (если уникальный)"""
        # Убедимся что таблица существует (на случай если база была удалена)
        self._init_database()
        self._init_excel()
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id FROM tracks 
            WHERE title = ? AND artist = ?
        ''', (track_info.get('title', ''), track_info.get('artist', '')))
        
        existing = cursor.fetchone()
        if existing:
            conn.close()
            return False, existing[0]
        
        cursor.execute('''
            INSERT INTO tracks (
                title, artist, album, spotify_url, soundcloud_url, youtube_music_url
            ) VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            track_info.get('title', 'Unknown'),
            track_info.get('artist', 'Unknown'),
            track_info.get('album', ''),
            track_info.get('spotify_url', ''),
            track_info.get('soundcloud_url', ''),
            track_info.get('youtube_music_url', ''),
        ))
        
        track_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        self._add_to_excel(track_info, track_id)
        
        return True, track_id
    
    def get_all_tracks(self, limit=100):
        """Получает все распознанные треки"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, title, artist, album, spotify_url, soundcloud_url, 
                   youtube_music_url, recognized_at
            FROM tracks 
            ORDER BY recognized_at DESC 
            LIMIT ?
        ''', (limit,))
        
        tracks = cursor.fetchall()
        conn.close()
        
        return tracks
    
    def get_random_tracks(self, limit=10):
        """Возвращает случайные треки (id, title, artist, ...)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, title, artist, album, spotify_url, soundcloud_url, 
                   youtube_music_url, recognized_at
            FROM tracks 
            ORDER BY RANDOM()
            LIMIT ?
        ''', (limit,))
        tracks = cursor.fetchall()
        conn.close()
        return tracks

    def get_track_count(self):
        """Возвращает количество уникальных треков"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) FROM tracks')
        count = cursor.fetchone()[0]
        conn.close()
        return count
    
    def delete_track(self, title, artist):
        """Удаляет трек из базы данных и Excel"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Удаляем из базы
        cursor.execute('''
            DELETE FROM tracks 
            WHERE title = ? AND artist = ?
        ''', (title, artist))
        
        conn.commit()
        conn.close()
        
        # Перестраиваем Excel из базы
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
            headers = ["#", "Исполнитель", "Название", "YouTube Music", "Дата/Время"]
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
            header_alignment = Alignment(horizontal="center", vertical="center")
            
            ws.column_dimensions['A'].width = 6
            ws.column_dimensions['B'].width = 30
            ws.column_dimensions['C'].width = 40
            ws.column_dimensions['D'].width = 50
            ws.column_dimensions['E'].width = 20
            
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_alignment
            
            # Данные из базы
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, artist, title, youtube_music_url, recognized_at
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
                track_id, artist, title, yt_url, recognized_at = track
                row_data = [row_idx - 1, artist, title, yt_url or '', recognized_at or '']
                
                for col, value in enumerate(row_data, 1):
                    cell = ws.cell(row=row_idx, column=col, value=value)
                    cell.alignment = data_alignment
                    cell.border = thin_border
                    
                    if col == 4 and value:
                        cell.hyperlink = value
                        cell.font = link_font
                
                if row_idx % 2 == 0:
                    row_fill = PatternFill(start_color="F0F0F0", end_color="F0F0F0", fill_type="solid")
                    for col in range(1, 6):
                        ws.cell(row=row_idx, column=col).fill = row_fill
            
            wb.save(self.EXCEL_FILE)
            
        except Exception as e:
            logger.error(f"Excel rebuild error: {e}")


class MusicRecognizer:
    """Основной класс распознавания музыки через Shazam (бесплатно, без лимитов!)"""
    
    # Интервал между распознаваниями (секунды)
    RECOGNITION_INTERVAL = 20  # 20 сек — Shazam бесплатный!
    
    def __init__(self, callback=None, api_token=None):
        self.audio_capture = AudioCapture()
        self.database = MusicDatabase()
        self.callback = callback
        self.is_running = False
        self._thread = None
        self.api_token = api_token  # Не нужен для Shazam, но оставляем для совместимости
        self._last_audio_hash = None
        self.pending_track = None
        self.pending_track_info = None
        self.last_confirmed_track = None  # чтобы не показывать тот же трек pending снова
    
    @staticmethod
    def compute_audio_hash(audio_data):
        """Вычисляет простой хэш аудио для определения смены трека"""
        # Используем среднее значение по сегментам как "отпечаток"
        if len(audio_data) < 1000:
            return None
        segment_size = len(audio_data) // 10
        fingerprint = []
        for i in range(10):
            segment = audio_data[i * segment_size:(i + 1) * segment_size]
            fingerprint.append(int(np.abs(segment).mean() * 1000))
        return tuple(fingerprint)
    
    @staticmethod
    def generate_music_urls(artist, title):
        """Генерирует ссылки на музыкальные сервисы"""
        search_query = f"{artist} {title}"
        encoded_query = quote(search_query)
        
        return {
            'spotify_url': f"https://open.spotify.com/search/{encoded_query}",
            'soundcloud_url': f"https://soundcloud.com/search?q={encoded_query}",
            'youtube_music_url': f"https://music.youtube.com/search?q={encoded_query}",
        }
    
    def recognize_audio(self, audio_bytes):
        """Распознает аудио через Shazam (БЕСПЛАТНО, без лимитов!)"""
        import os
        from pydub import AudioSegment
        
        # Путь к локальному ffmpeg
        ffmpeg_path = os.path.join(
            os.path.dirname(__file__), 
            "ffmpeg", "ffmpeg-8.0.1-full_build", "bin", "ffmpeg.exe"
        )
        ffprobe_path = os.path.join(
            os.path.dirname(__file__), 
            "ffmpeg", "ffmpeg-8.0.1-full_build", "bin", "ffprobe.exe"
        )
        
        # Настраиваем pydub
        AudioSegment.converter = ffmpeg_path
        AudioSegment.ffmpeg = ffmpeg_path
        AudioSegment.ffprobe = ffprobe_path
        
        # Также добавляем в PATH на всякий случай
        ffmpeg_bin = os.path.dirname(ffmpeg_path)
        if ffmpeg_bin not in os.environ.get('PATH', ''):
            os.environ['PATH'] = ffmpeg_bin + os.pathsep + os.environ.get('PATH', '')
        
        from ShazamAPI import Shazam
        
        try:
            logger.info(f"Sending to Shazam ({len(audio_bytes)} bytes)...")
            
            shazam = Shazam(audio_bytes)
            recognize_generator = shazam.recognizeSong()
            
            result = next(recognize_generator, None)
            
            if result and len(result) > 1:
                track_data = result[1]
                
                if 'track' in track_data:
                    track = track_data['track']
                    
                    artist = track.get('subtitle', 'Unknown')
                    title = track.get('title', 'Unknown')
                    
                    logger.info(f"Shazam found: {artist} - {title}")
                    
                    urls = self.generate_music_urls(artist, title)
                    
                    return {
                        'title': title,
                        'artist': artist,
                        'album': '',
                        'spotify_url': urls['spotify_url'],
                        'soundcloud_url': urls['soundcloud_url'],
                        'youtube_music_url': urls['youtube_music_url'],
                    }
            
            logger.info("Shazam: No match")
            return None
            
        except StopIteration:
            logger.info("Shazam: No match")
            return None
        except Exception as e:
            logger.error(f"Shazam error: {e}")
            return None
    
    def clear_pending(self):
        """Сброс pending (вызывается из GUI при закрытии или ручном подтверждении)"""
        self.pending_track = None
        self.pending_track_info = None

    def force_confirm_track(self, track_info):
        """Ручное подтверждение из GUI — запоминаем трек, чтобы не показывать pending снова"""
        track_key = f"{track_info['artist']} - {track_info['title']}"
        self.last_confirmed_track = track_key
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
                audio_data = self.audio_capture.capture_audio(duration_seconds=6)
                
                audio_level = np.abs(audio_data).mean()
                logger.info(f"Audio level: {audio_level:.4f}")
                
                # Пропускаем только реальную тишину (порог 0.005 ≈ 0.5% от полной шкалы)
                if audio_level < 0.005:
                    logger.info("Silence/low volume, skipping...")
                    silence_count += 1
                    self.pending_track = None
                    if silence_count >= 3 and not self.audio_capture._manual_device:
                        logger.info("Multiple silence detections, scanning other loopback devices...")
                        if self.audio_capture.try_find_active_device():
                            silence_count = 0
                    self._interruptible_sleep(5)
                    continue
                
                silence_count = 0
                
                wav_bytes = self.audio_capture.audio_to_wav_bytes(audio_data)
                
                logger.info("Recognizing...")
                track_info = self.recognize_audio(wav_bytes)
                
                if track_info:
                    track_key = f"{track_info['artist']} - {track_info['title']}"
                    
                    # Уже подтверждённый трек продолжает играть (в т.ч. вручную подтверждённый)
                    if track_key == self.last_confirmed_track:
                        logger.info(f"Same track still playing: {track_key}")
                        self.pending_track = None
                    
                    # Кандидат подтвердился (распознался 2 раза подряд)
                    elif track_key == self.pending_track:
                        logger.info(f"CONFIRMED: {track_key}")
                        is_new, track_id = self.database.add_track(self.pending_track_info)
                        self.last_confirmed_track = track_key
                        self.pending_track = None
                        self.pending_track_info = None
                        
                        if is_new:
                            logger.info(f"NEW #{track_id}: {track_info['artist']} - {track_info['title']}")
                        else:
                            logger.info(f"Already in DB: {track_info['artist']} - {track_info['title']}")
                        
                        if self.callback:
                            self.callback(track_info, is_new=is_new, is_pending=False)
                    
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
                
                self._interruptible_sleep(self.RECOGNITION_INTERVAL)
                
            except Exception as e:
                logger.error(f"Loop error: {e}", exc_info=True)
                self._interruptible_sleep(5)
    
    def start(self):
        """Запускает распознавание в фоновом потоке"""
        if self.is_running:
            return
        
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
        if self._thread:
            self._thread.join(timeout=8)
        logger.info("Music Recognizer stopped")
    
    def recognize_once(self):
        """Однократное распознавание"""
        logger.info("recognize_once: Capturing audio...")
        audio_data = self.audio_capture.capture_audio(duration_seconds=6)
        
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


def main():
    """Консольный режим"""
    print("=" * 60)
    print("  Music Recognizer")
    print("  Tracks are saved to recognized_tracks.xlsx")
    print("=" * 60)
    print("\nCommands: r=recognize, s=start, p=stop, l=list, o=open, q=quit")
    print("=" * 60)
    
    def on_track_recognized(track_info, is_new):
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
