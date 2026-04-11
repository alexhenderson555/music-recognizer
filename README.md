# Music Recognizer

## Что делает продукт

Распознаёт музыку, которая **играет на компьютере** (браузер, плеер и т.д.): захват **системного аудио** (loopback), отправка на сервис распознавания, сохранение треков в **SQLite**, экспорт в **CSV**. Режимы: **консоль**, **GUI (Tkinter)**, **трей**.

## Преимущества

- Работает с тем, что слышно в системе, в т.ч. **Bluetooth-наушники** (устройство вывода по умолчанию).
- Бесплатный лимит **AudD** (до ~300 запросов/день без регистрации; с токеном — больше).
- Ссылки на Spotify, Apple Music, YouTube, Deezer; история не теряется (БД).
- Не нужен Rust-сборочный тулчейн.

## Установка

```powershell
cd music_recognizer
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Скопируйте **`settings.example.json`** → **`settings.json`** при необходимости (токены AudD, Last.fm). **`settings.json`** не коммитьте.

Проверка зависимостей:

```powershell
python -c "import soundcard; print('soundcard OK')"
python -c "from shazamio import Shazam; print('shazamio OK')"
```

**Запуск:**

| Режим | Команда |
|--------|---------|
| GUI | `python gui_app.py` |
| Трей | `python tray_app.py` |
| Консоль | `python music_recognizer.py` (команды `r/s/p/l/e/q` — см. ниже в разделе «Консоль») |

Переменная **`AUDD_API_TOKEN`** — если нужен свой ключ с [audd.io](https://audd.io/).

## Траблшутинг

| Проблема | Что проверить |
|----------|----------------|
| «Трек не распознан» | Громкость, длина фрагмента; миксы и лайв сложнее; лимит AudD |
| Ошибки **soundcard** | `pip uninstall soundcard` → `pip install soundcard --upgrade`; при необходимости **pyaudiowpatch** |
| Нет уведомлений (Windows) | `pip install win10toast-click` |
| Пустой захват | Устройство вывода по умолчанию, не отключён ли loopback в драйверах |
| Много ложных срабатываний | Порог громкости и `duration_seconds` в `music_recognizer.py` |

## Как это работает (кратко)

1. Захват loopback → фрагмент аудио.  
2. Отправка на AudD (или альтернативный движок в коде).  
3. Запись в SQLite, уведомление при новом треке.

## Консольные команды

- `r` — распознать сейчас  
- `s` — автораспознавание  
- `p` — пауза  
- `l` — последние треки  
- `e` — экспорт CSV  
- `q` — выход  

## Структура

```
music_recognizer/
├── music_recognizer.py   # Ядро
├── gui_app.py
├── tray_app.py
├── requirements.txt
└── recognized_tracks.db  # создаётся автоматически
```

## Экспорт

Файл вроде `my_recognized_tracks.csv`: название, исполнитель, альбом, жанр, дата, ссылки.

## Лицензия

Свободное использование; AudD — сторонний сервис с бесплатным планом.
