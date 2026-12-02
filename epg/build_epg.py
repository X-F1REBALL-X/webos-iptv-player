#!/usr/bin/env python3
import gzip
import html
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Jerusalem")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "replace")

def fmt_dt(dt):
    return dt.astimezone(TZ).strftime("%Y%m%d%H%M%S %z")

def esc(s):
    return html.escape((s or "").strip(), quote=False)

channels = []
programmes = []

def add_channel(cid, name):
    channels.append((cid, name))

def add_prog(cid, start_dt, stop_dt, title, desc=""):
    if stop_dt <= start_dt:
        stop_dt = start_dt + timedelta(minutes=30)
    programmes.append((cid, start_dt, stop_dt, title, desc))

# 1. Charlton Sport 1, 2, 3, 4, 6 (today + 3 days)
sport_map = [
    (2, "charlton.sport1.il", "YES Sport 1"),
    (3, "charlton.sport2.il", "YES Sport 2"),
    (4, "charlton.sport3.il", "YES Sport 3"),
    (5, "charlton.sport4.il", "YES Sport 4"),
    (1, "charlton.sport6.il", "YES Sport 6"),
]
today = datetime.now(TZ).date()
for ch_num, cid, cname in sport_map:
    add_channel(cid, cname)
    day_items = []
    for d_off in range(4):
        d = today + timedelta(days=d_off)
        ds = d.strftime("%Y-%m-%d")
        try:
            raw = fetch(f"https://sport1.maariv.co.il/wp-json/sport1/v1/broadcast/day/{ds}/channel/{ch_num}")
            if raw.startswith('"'):
                raw = json.loads(raw)
        except Exception:
            continue
        blocks = re.findall(
            r'class="show-starting-time">\s*(\d{2}:\d{2})\s*</p>.*?class="show-name">\s*(.*?)\s*</p>(?:.*?class="show-description">(.*?)</p>)?',
            raw,
            re.S,
        )
        for hm, title, desc in blocks:
            hh, mm = map(int, hm.split(":"))
            start_dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
            t_clean = html.unescape(re.sub(r"<[^>]+>", "", title)).strip()
            d_clean = html.unescape(re.sub(r"<[^>]+>", "", desc or "")).strip()
            day_items.append((start_dt, t_clean, d_clean))
    day_items.sort(key=lambda x: x[0])
    for i, (st, t_clean, d_clean) in enumerate(day_items):
        en = day_items[i + 1][0] if i + 1 < len(day_items) else st + timedelta(hours=1)
        if en - st > timedelta(hours=6):
            en = st + timedelta(hours=2)
        add_prog(cid, st, en, t_clean, d_clean)

# 2. Kan Radio stations (liveSchedule JSON embedded in each station page)
kan_map = [
    ("kan-b", "radio.kan.b.il", "כאן ב"),
    ("kan-gimel", "radio.kan.gimel.il", "כאן גימל"),
    ("kan-88", "radio.kan.88.il", "כאן 88"),
    ("kan-tarbut", "radio.kan.tarbut.il", "כאן תרבות"),
    ("kan-music", "radio.kan.music.il", "כאן קול המוזיקה"),
]
for slug, cid, cname in kan_map:
    add_channel(cid, cname)
    try:
        page = fetch(f"https://www.kan.org.il/content/kan/{slug}/")
        m = re.search(r"liveSchedule\.push\((\{.*?\})\);", page)
        if not m:
            continue
        data = json.loads(m.group(1))
        for item in data.get("SchedulelItems") or []:
            st_ts = item.get("StartTime")
            en_ts = item.get("EndTime")
            if not st_ts or not en_ts:
                continue
            st = datetime.fromtimestamp(float(st_ts), tz=timezone.utc).astimezone(TZ)
            en = datetime.fromtimestamp(float(en_ts), tz=timezone.utc).astimezone(TZ)
            title = (item.get("ProgramName") or item.get("EpisodeName") or "").strip()
            desc = (item.get("EpisodeName") or "").strip()
            if desc == title:
                desc = ""
            if title:
                add_prog(cid, st, en, title, desc)
    except Exception:
        continue

# 3. 103FM daily schedule from /programs/
add_channel("radio.103fm.il", "103FM")
try:
    h103 = fetch("https://103fm.maariv.co.il/programs/")
    cards = re.findall(
        r'class="program_speaker_name"[^>]*>(.*?)</div>.*?<div class="program_all_link">.*?<div[^>]*>([^<]*\d{2}:\d{2}[^<]*)</div>',
        h103,
        re.S,
    )
    slots_weekday = []
    slots_fri = []
    slots_sat = []
    for spk, info in cards:
        spk = html.unescape(re.sub(r"<[^>]+>", "", spk)).strip()
        info = html.unescape(info).strip()
        tm = re.search(r"(\d{2}):(\d{2})", info)
        if not tm:
            continue
        hh, mm = int(tm.group(1)), int(tm.group(2))
        prog_name = info.split("|")[0].strip()
        title = f"{prog_name} - {spk}" if prog_name and prog_name != spk else (spk or prog_name)
        if "שבת" in info:
            slots_sat.append((hh, mm, title))
        elif "שישי" in info:
            slots_fri.append((hh, mm, title))
        else:
            slots_weekday.append((hh, mm, title))
            if "כל יום" in info:
                slots_fri.append((hh, mm, title))
                slots_sat.append((hh, mm, title))
    for d_off in range(4):
        d = today + timedelta(days=d_off)
        wd = d.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
        slots = slots_fri if wd == 4 else (slots_sat if wd == 5 else slots_weekday)
        slots = sorted(set(slots))
        for i, (hh, mm, title) in enumerate(slots):
            st = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
            if i + 1 < len(slots):
                nh, nm, _ = slots[i + 1]
                en = datetime(d.year, d.month, d.day, nh, nm, tzinfo=TZ)
            else:
                en = datetime(d.year, d.month, d.day, 23, 59, tzinfo=TZ)
            add_prog("radio.103fm.il", st, en, title, "רדיו 103FM")
except Exception:
    pass

# Write XMLTV
lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="il-custom-epg">']
for cid, cname in channels:
    lines.append(f'  <channel id="{esc(cid)}"><display-name lang="he">{esc(cname)}</display-name></channel>')
for cid, st, en, title, desc in programmes:
    lines.append(f'  <programme start="{fmt_dt(st)}" stop="{fmt_dt(en)}" channel="{esc(cid)}">')
    lines.append(f'    <title lang="he">{esc(title)}</title>')
    if desc:
        lines.append(f'    <desc lang="he">{esc(desc)}</desc>')
    lines.append('  </programme>')
lines.append('</tv>')
xml_bytes = "\n".join(lines).encode("utf-8")

out_xml = "epg.xml"
out_gz = "epg.xml.gz"
open(out_xml, "wb").write(xml_bytes)
with gzip.open(out_gz, "wb") as f:
    f.write(xml_bytes)

# Report counts
by_ch = {}
for cid, *_ in programmes:
    by_ch[cid] = by_ch.get(cid, 0) + 1
print(f"Wrote {len(channels)} channels, {len(programmes)} programmes ({len(xml_bytes)//1024}KB xml, {len(open(out_gz,'rb').read())//1024}KB gz)")
for cid, cname in channels:
    print(f"  {cid:22s} ({cname}): {by_ch.get(cid,0)} progs")
