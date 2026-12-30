from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from ec_policy.signer import resolve_safe_data_path

DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tnved_eaeu.db"

NALOG_TNVED_URL = "https://data.nalog.ru/files/tnved/tnved.zip"
OPENCUSTOMS_CSV_URL = "https://raw.githubusercontent.com/infoculture/opencustoms/master/data/tnved.csv.zip"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

DOMAIN_SYNONYMS: dict[str, str] = {
    "8413": "питательный насос циркуляционный сетевой подкачивающий погружной водоснабжение",
    "841370": "питательный насос центробежный многоступенчатый одноступенчатый сетевой конденсатный",
    "8413708900": "питательный насос многоступенчатый ПЭ энергетический",
    "850440": "частотный преобразователь ЧРП преобразователь частоты АИН инвертор выпрямитель источник питания",
    "8501": "электродвигатель двигатель переменного тока асинхронный синхронный серводвигатель привод",
    "8537": "пульт шкаф панель щит управления автоматика АСУ ТП КИП",
    "8541": "полупроводниковый диод выпрямительный диод Шоттки стабилитрон варикап фотодиод тиристор транзистор IGBT MOSFET",
    "854110": "полупроводниковый диод выпрямительный импульсный диод Шоттки стабилитрон зенеровский диод варикап",
    "854141": "светодиод светодиодный LED излучающий диод",
    "854149": "фотодиод фотоэлемент солнечный элемент оптопара фоторезистор",
    "8486": "оборудование полупроводниковое производство пластин подложек эпитаксия литография травление",
    "3818": "кремний монокристаллический подложка пластина полупроводниковая карбид кремния SiC GaN легированная",
    "284920": "карбид кремния SiC абразивный порошок",
    "7208": "прокат горячекатаный сталь углеродистая нелегированная лист рулон Ст3 20к 08пс 08кп",
    "7209": "прокат холоднокатаный сталь углеродистая лист рулон 08Ю 08пс IF сталь автомобильный",
    "7210": "прокат оцинкованный покрытый цинком полимерный лист DX51D DX52D DX53D DX54D DX56D DX57D 08Ю",
    "7225": "прокат легированная сталь лист рулон 09Г2С 17Г1С 65Г 40Х 30ХГСА высокопрочная хладостойкая С440 Ст80",
    "7226": "прокат узкий лента штрипс легированная сталь аморфная лента Fe-Si-B Finemet электротехническая сталь",
    "7326": "изделия черных металлов стальная деталь конструкция ковш защитная труба МНЛЗ оснастка",
    "8481": "арматура трубопроводная клапан задвижка кран вентиль затвор регулятор расхода узел подачи газа",
    "9030": "осциллограф анализатор спектра мультиметр магнетометр феррозонд измерение электрических магнитных величин",
    "9031": "испытательный стенд измерительный прибор датчик контроля вибростенд координатно-измерительная машина",
    "9015": "геофизический прибор магнитометр градиентометр геодезический тахеометр сейсмограф",
    "9013": "лазер оптический прибор жидкокристаллическое устройство телескоп оптический прицел",
    "8806": "беспилотный летательный аппарат БПЛА БАС дрон квадрокоптер мультиротор",
    "280421": "аргон инертный газ защитный газ продувка",
    "280450": "бор порошок бора элементарный",
    "8543": "плазматрон генератор плазмы ускоритель частиц генератор сигналов шифровальное устройство",
}


def _clean_text(s: str) -> str:
    s = (s or "").replace("\xa0", " ")
    s = re.sub(r",(?!\s)", ", ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _strip_dash_prefix(s: str) -> str:
    s = _clean_text(s)
    s = re.sub(r"^(?:[-–—]+\s*)+", "", s).strip()
    s = re.sub(r"\d+\)$", "", s).strip()
    return s


def _http_get_bytes(url: str, timeout: int) -> bytes:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return bytes(resp.read())


def _fetch_nalog_zip() -> bytes:
    cache = DATA_DIR / "_cache_nalog_tnved.zip"
    if cache.exists() and cache.stat().st_size > 100_000:
        return cache.read_bytes()
    last_exc: Exception | None = None
    for attempt in range(4):
        try:
            content = _http_get_bytes(NALOG_TNVED_URL, timeout=60)
            cache.write_bytes(content)
            return content
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to download {NALOG_TNVED_URL}: {last_exc}")


def _fetch_opencustoms_intermediate() -> dict[str, str]:
    cache = DATA_DIR / "_cache_opencustoms_tnved.csv.zip"
    try:
        if cache.exists() and cache.stat().st_size > 50_000:
            raw_zip = cache.read_bytes()
        else:
            raw_zip = _http_get_bytes(OPENCUSTOMS_CSV_URL, timeout=30)
            cache.write_bytes(raw_zip)
        out: dict[str, str] = {}
        with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
            csv_bytes = z.read(z.namelist()[0])
        reader = csv.reader(io.StringIO(csv_bytes.decode("utf-8", errors="replace")))
        for row in reader:
            if len(row) >= 2:
                code = re.sub(r"\D", "", row[0])
                name = _clean_text(row[1])
                if len(code) in (4, 6, 8) and name and not name.startswith("."):
                    out[code] = name
        return out
    except (urllib.error.URLError, TimeoutError, OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        print(f"Warning: intermediate CSV fetch skipped ({exc})")
        return {}


def _parse_nalog_tnved() -> tuple[dict[str, dict[str, str]], list[dict[str, Any]]]:
    raw_zip = _fetch_nalog_zip()
    inter = _fetch_opencustoms_intermediate()

    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        names_map = {n.lower(): n for n in z.namelist()}
        txt1 = z.read(names_map["tnved1.txt"]).decode("cp866", errors="replace").splitlines()
        txt2 = z.read(names_map["tnved2.txt"]).decode("cp866", errors="replace").splitlines()
        txt3 = z.read(names_map["tnved3.txt"]).decode("cp866", errors="replace").splitlines()
        txt4 = z.read(names_map["tnved4.txt"]).decode("cp866", errors="replace").splitlines()

    sections: dict[str, str] = {}
    for line in txt1[1:]:
        parts = line.split("|")
        if len(parts) >= 2 and (line.strip().endswith("||") or len(parts) < 5):
            sec = parts[0].strip()
            title = _clean_text(parts[1])
            if sec.isdigit() and title:
                sections[sec.zfill(2)] = title

    chapters: dict[str, dict[str, str]] = {}
    for line in txt2[1:]:
        parts = line.split("|")
        if len(parts) >= 3 and (line.strip().endswith("||") or parts[-2] == ""):
            sec = parts[0].strip().zfill(2)
            chap = parts[1].strip().zfill(2)
            title = _clean_text(parts[2])
            notes = _clean_text(parts[3]) if len(parts) > 3 else ""
            if chap.isdigit() and title:
                chapters[chap] = {
                    "chapter": chap,
                    "section": sec,
                    "section_title": sections.get(sec, ""),
                    "title": title,
                    "notes": notes[:4000],
                }

    pos4_map: dict[str, str] = {}
    for line in txt3[1:]:
        parts = line.split("|")
        if len(parts) >= 3:
            grp = parts[0].strip().zfill(2)
            pos = parts[1].strip().zfill(2)
            name = _clean_text(parts[2])
            end_date = parts[4].strip() if len(parts) > 4 else ""
            if grp.isdigit() and pos.isdigit() and name:
                code4 = grp + pos
                if end_date == "" or code4 not in pos4_map:
                    pos4_map[code4] = name

    leaves: list[tuple[str, str]] = []
    seen_10: set[str] = set()
    for line in txt4[1:]:
        if not line.strip().endswith("||"):
            continue
        parts = line.split("|")
        if len(parts) < 4:
            continue
        grp = parts[0].strip().zfill(2)
        pos = parts[1].strip().zfill(2)
        sub = re.sub(r"\D", "", parts[2]).ljust(6, "0")[:6]
        raw_desc = _clean_text(parts[3])
        code10 = grp + pos + sub
        if len(code10) == 10 and code10 not in seen_10:
            seen_10.add(code10)
            leaves.append((code10, raw_desc))

    nodes: list[dict[str, Any]] = []

    for chap, info in sorted(chapters.items()):
        syn = DOMAIN_SYNONYMS.get(chap, "")
        nodes.append({
            "code": chap,
            "level": 2,
            "parent_code": "",
            "chapter": chap,
            "pos4": "",
            "short_name": info["title"],
            "full_name": f"Группа {chap}. {info['title']}",
            "search_text": f"{chap} {info['title']} {info['section_title']} {syn}".strip(),
        })

    all_pos4 = sorted(set(pos4_map.keys()) | {c[:4] for c, _ in leaves})
    for p4 in all_pos4:
        chap = p4[:2]
        chap_title = chapters.get(chap, {}).get("title", "")
        title4 = pos4_map.get(p4) or inter.get(p4) or ""
        if not title4:
            direct = next((_strip_dash_prefix(d) for c, d in leaves if c == p4 + "000000"), "")
            title4 = direct or chap_title
        syn = DOMAIN_SYNONYMS.get(p4, "")
        nodes.append({
            "code": p4,
            "level": 4,
            "parent_code": chap,
            "chapter": chap,
            "pos4": p4,
            "short_name": title4,
            "full_name": f"{title4} ({chap_title})" if chap_title else title4,
            "search_text": f"{p4} {title4} {chap_title} {syn}".strip(),
        })

    leaves_by_6: dict[str, list[tuple[str, str]]] = {}
    for c10, d in leaves:
        leaves_by_6.setdefault(c10[:6], []).append((c10, d))

    for p6, group_leaves in sorted(leaves_by_6.items()):
        p4 = p6[:4]
        chap = p6[:2]
        title4 = pos4_map.get(p4) or inter.get(p4) or ""
        name6 = inter.get(p6, "")
        if not name6:
            useful = [
                _strip_dash_prefix(d)
                for _, d in group_leaves
                if _strip_dash_prefix(d).lower() not in ("прочие", "прочая", "прочее")
            ]
            if useful:
                name6 = "; ".join(dict.fromkeys(useful[:3]))
            else:
                name6 = title4
        syn = DOMAIN_SYNONYMS.get(p6, "") or DOMAIN_SYNONYMS.get(p4, "")
        full6 = f"{title4} — {name6}" if title4 and name6.lower() not in title4.lower() else name6
        nodes.append({
            "code": p6,
            "level": 6,
            "parent_code": p4,
            "chapter": chap,
            "pos4": p4,
            "short_name": name6,
            "full_name": full6,
            "search_text": f"{p6} {p4} {name6} {title4} {syn}".strip(),
        })

    for c10, raw_desc in leaves:
        p4 = c10[:4]
        p6 = c10[:6]
        p8 = c10[:8]
        chap = c10[:2]
        clean_d = _strip_dash_prefix(raw_desc)
        title4 = pos4_map.get(p4) or ""
        title6 = inter.get(p6, "")
        title8 = inter.get(p8, "")
        parts_chain = []
        if title4:
            parts_chain.append(title4)
        if title6 and title6.lower() not in " ".join(parts_chain).lower():
            parts_chain.append(title6)
        if title8 and title8.lower() not in " ".join(parts_chain).lower():
            parts_chain.append(title8)
        if clean_d and clean_d.lower() not in " ".join(parts_chain).lower():
            parts_chain.append(clean_d)
        full_chain = " — ".join(parts_chain) if parts_chain else clean_d
        if clean_d.lower() in ("прочие", "прочее", "прочая") or len(clean_d) < 6:
            short_display = " — ".join(parts_chain[-2:]) if len(parts_chain) >= 2 else full_chain
        else:
            short_display = (
                f"{title4} — {clean_d}"
                if title4 and len(clean_d) < 40 and title4.lower() not in clean_d.lower()
                else clean_d
            )
        syn = " ".join(
            s
            for s in (
                DOMAIN_SYNONYMS.get(c10, ""),
                DOMAIN_SYNONYMS.get(p6, ""),
                DOMAIN_SYNONYMS.get(p4, ""),
            )
            if s
        )
        nodes.append({
            "code": c10,
            "level": 10,
            "parent_code": p6,
            "chapter": chap,
            "pos4": p4,
            "short_name": short_display[:350],
            "full_name": full_chain[:800],
            "search_text": f"{c10} {p6} {p4} {full_chain} {syn}".strip(),
        })

    return chapters, nodes


def _extract_decree_tnved_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    flat_path = DATA_DIR / "export_control_1299_flat.json"
    if flat_path.exists():
        try:
            flat_items = json.loads(flat_path.read_text(encoding="utf-8"))
            for item in flat_items:
                pos = str(item.get("id") or "").strip().rstrip(".")
                title = _clean_text(str(item.get("name") or ""))
                category = _clean_text(str(item.get("category") or ""))
                codes = item.get("tnved_4d") or []
                for c in codes:
                    c_clean = re.sub(r"\D", "", str(c))
                    if len(c_clean) >= 4:
                        key = ("1299", pos, c_clean)
                        if key not in seen:
                            seen.add(key)
                            rows.append({
                                "decree": "1299",
                                "position": pos,
                                "title": title[:600],
                                "category": category[:200],
                                "tnved_code": c_clean,
                                "tnved_4d": c_clean[:4],
                            })
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"Warning reading flat json: {exc}")

    pos_re = re.compile(r"(?m)^(\d+(?:\.\d+)+)\.?\s+(.+)$")
    code_re = re.compile(r"\b(\d{4}(?:\s+\d{2}(?:\s+\d{3}\s+\d)?)?)\b")

    for decree in ("1299", "1288", "1286", "1285", "1284", "1287", "1003", "1030"):
        fpath = resolve_safe_data_path(DATA_DIR, f"{decree}.txt")
        if not fpath.exists():
            continue
        lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        cur_pos = ""
        cur_title = ""
        cur_cat = ""
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"^(?:Категория|Список|Раздел)\s+\d+", stripped, re.IGNORECASE):
                cur_cat = _clean_text(stripped)[:200]
            mp = pos_re.match(stripped)
            if mp:
                cur_pos = mp.group(1).rstrip(".")
                cur_title = _clean_text(mp.group(2))
            if not cur_pos:
                continue
            for mc in code_re.finditer(stripped):
                raw_c = re.sub(r"\D", "", mc.group(1))
                if len(raw_c) not in (4, 6, 8, 9, 10):
                    continue
                chap_num = int(raw_c[:2])
                if not (1 <= chap_num <= 97) or (1990 <= int(raw_c[:4]) <= 2030):
                    continue
                before = stripped[max(0, mc.start() - 12):mc.start()].lower()
                if any(w in before for w in ("№", "n ", "от ", "пост", "указ", "фз", "пункт", "п.", "ст.")):
                    continue
                if len(raw_c) == 9:
                    raw_c = raw_c + "0"
                key = (decree, cur_pos, raw_c)
                if key not in seen:
                    seen.add(key)
                    rows.append({
                        "decree": decree,
                        "position": cur_pos,
                        "title": cur_title[:600],
                        "category": cur_cat[:200],
                        "tnved_code": raw_c,
                        "tnved_4d": raw_c[:4],
                    })

    return rows


def build_database() -> None:
    print("Downloading/parsing official EAEU TN VED catalog...")
    chapters, nodes = _parse_nalog_tnved()
    print(f"Parsed {len(chapters)} chapters, {len(nodes)} TN VED nodes (levels 2/4/6/10).")

    print("Indexing all export-control decrees...")
    decree_rows = _extract_decree_tnved_rows()
    print(f"Indexed {len(decree_rows)} decree-to-TNVED links across all decrees.")

    tmp_db = DB_PATH.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    con = sqlite3.connect(str(tmp_db))
    try:
        con.executescript(
            """
            PRAGMA journal_mode = DELETE;
            CREATE TABLE tnved_chapters (
                chapter TEXT PRIMARY KEY,
                section TEXT,
                section_title TEXT,
                title TEXT,
                notes TEXT
            );
            CREATE TABLE tnved_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                level INTEGER NOT NULL,
                parent_code TEXT,
                chapter TEXT,
                pos4 TEXT,
                short_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                search_text TEXT NOT NULL
            );
            CREATE INDEX idx_tnved_level ON tnved_nodes(level);
            CREATE INDEX idx_tnved_pos4 ON tnved_nodes(pos4);
            CREATE INDEX idx_tnved_parent ON tnved_nodes(parent_code);

            CREATE VIRTUAL TABLE tnved_fts USING fts5(
                code UNINDEXED,
                level UNINDEXED,
                short_name,
                full_name,
                search_text,
                content='tnved_nodes',
                content_rowid='id',
                tokenize='unicode61'
            );

            CREATE TABLE decree_tnved_index (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                decree TEXT NOT NULL,
                position TEXT NOT NULL,
                title TEXT NOT NULL,
                category TEXT,
                tnved_code TEXT NOT NULL,
                tnved_4d TEXT NOT NULL
            );
            CREATE INDEX idx_decree_tnved4 ON decree_tnved_index(tnved_4d);
            CREATE INDEX idx_decree_tnved_code ON decree_tnved_index(tnved_code);
            """
        )

        con.executemany(
            "INSERT INTO tnved_chapters (chapter, section, section_title, title, notes) VALUES (?, ?, ?, ?, ?)",
            [(c["chapter"], c["section"], c["section_title"], c["title"], c["notes"]) for c in chapters.values()],
        )

        con.executemany(
            "INSERT INTO tnved_nodes (code, level, parent_code, chapter, pos4, short_name, full_name, search_text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    n["code"],
                    n["level"],
                    n["parent_code"],
                    n["chapter"],
                    n["pos4"],
                    n["short_name"],
                    n["full_name"],
                    n["search_text"],
                )
                for n in nodes
            ],
        )

        con.execute(
            "INSERT INTO tnved_fts(rowid, code, level, short_name, full_name, search_text) "
            "SELECT id, code, level, short_name, full_name, search_text FROM tnved_nodes WHERE level >= 4"
        )

        con.executemany(
            "INSERT INTO decree_tnved_index (decree, position, title, category, tnved_code, tnved_4d) VALUES (?, ?, ?, ?, ?, ?)",
            [(r["decree"], r["position"], r["title"], r["category"], r["tnved_code"], r["tnved_4d"]) for r in decree_rows],
        )

        con.commit()
    finally:
        con.close()

    if DB_PATH.exists():
        DB_PATH.unlink()
    tmp_db.rename(DB_PATH)

    for cache_name in ("_cache_nalog_tnved.zip", "_cache_opencustoms_tnved.csv.zip"):
        cp = DATA_DIR / cache_name
        if cp.exists():
            cp.unlink()

    print(f"Successfully built {DB_PATH} ({DB_PATH.stat().st_size / (1024*1024):.2f} MB)")


if __name__ == "__main__":
    build_database()
