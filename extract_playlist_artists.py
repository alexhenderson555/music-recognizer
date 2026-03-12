"""Извлекает артистов из YouTube Music плейлиста"""
import yt_dlp
import sys
import io

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

def clean(s):
    return ''.join(c for c in s if ord(c) < 0x10000 and c.isprintable() or c in ' -&').strip()

url = sys.argv[1] if len(sys.argv) > 1 else 'https://www.youtube.com/playlist?list=PLA3d1_8lQ27lWGHSqY5qVO_gY4SRYmkLA'
opts = {'quiet': True, 'extract_flat': 'in_playlist', 'ignoreerrors': True, 'no_warnings': True}

with yt_dlp.YoutubeDL(opts) as ydl:
    info = ydl.extract_info(url, download=False)
    entries = info.get('entries') or []
    artists = set()
    skip = {'1001Tracklists', 'Beatport', 'A State Of Trance', 'Bar 25 Music', 'Anjunadeep',
            'Armada Music TV', 'Armada Record Box', 'Afro House Source', 'Afro House & Tech Nation',
            'BETTER RADIO', 'BEAT MUSIC', '3 STEP Mix'}  # каналы/миксеры, не артисты
    for e in entries:
        if not e:
            continue
        u = e.get('uploader') or e.get('channel')
        if u and len(u) > 1 and len(u) < 70:
            a = clean(u.replace(' - Topic', ''))
            if a and a not in skip and not a.startswith('AFRO ') and 'Mix' not in a:
                artists.add(a)
        t = e.get('title') or ''
        if ' - ' in t:
            a = clean(t.split(' - ')[0])
            if len(a) > 2 and len(a) < 70 and a not in skip:
                artists.add(a)
    artists = sorted(a for a in artists if a and len(a) > 1)
    for a in artists:
        print(a)
