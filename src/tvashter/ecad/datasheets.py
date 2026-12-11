"""Local SQLite FTS5 Datasheet Indexer & Verified Reference Datasheet Cards.

Eliminates AI pinout/voltage hallucinations by giving agents instant full-text search
over verified component datasheets and any PDF/Markdown/Text files dropped into
``elec/datasheets/``.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
import subprocess
import zlib
from pathlib import Path
from typing import Any

BUILTIN_DATASHEETS: list[dict[str, Any]] = [
    {
        "part_number": "ESP32-S3-WROOM-1",
        "vendor": "Espressif",
        "category": "mcu",
        "supply_v": "3.0V – 3.6V (abs max 3.6V)",
        "summary": "Dual-core Xtensa LX7 Wi-Fi/BLE 5.0 MCU, native USB OTG on GPIO19 (D-) and GPIO20 (D+). Requires 10uF + 100nF decoupling on 3V3 pin, 10k pull-up + 1uF RC reset on EN pin. Strapping pins: GPIO0 (Boot), GPIO3, GPIO45, GPIO46. Default I2C safe pins: GPIO8 (SDA), GPIO9 (SCL).",
        "source": "builtin:espressif/esp32-s3-wroom-1",
    },
    {
        "part_number": "BQ25620",
        "vendor": "Texas Instruments",
        "category": "charger",
        "supply_v": "3.9V – 18V VBUS input, 1-cell Li-Ion 4.2V charge",
        "summary": "I2C-controlled 3.5A 1-cell buck Li-Ion/LiPo battery charger with NVDC power path management (I2C addr 0x6A). Supports USB-C input current limiting, JEITA NTC thermistor TS pin, and ship mode for ultra-low quiescent battery drain.",
        "source": "builtin:ti/bq25620",
    },
    {
        "part_number": "TP4056",
        "vendor": "NanJing Top Power",
        "category": "charger",
        "supply_v": "4.0V – 8.0V VBUS input, 4.2V +/-1.5% charge",
        "summary": "1A standalone linear Li-Ion battery charger in SOP-8-EP. PROG resistor sets charge current: R_PROG = 1200 / I_BAT (2.4k ohm = 500mA, 1.2k ohm = 1000mA). Requires 10uF input and output capacitors; note linear thermal dissipation P = (VBUS - VBAT) * I_CHG.",
        "source": "builtin:toppower/tp4056",
    },
    {
        "part_number": "SCD41",
        "vendor": "Sensirion",
        "category": "sensor",
        "supply_v": "2.4V – 5.5V (typ 3.3V)",
        "summary": "Photoacoustic NDIR CO2 sensor (400–5000 ppm) with integrated SHT4x temperature and humidity sensor. I2C address 0x62 with 4.7k-10k pull-ups on SDA/SCL. Requires unobstructed enclosure air-vent membrane and thermal isolation away from LDO/charger heat sources.",
        "source": "builtin:sensirion/scd41",
    },
    {
        "part_number": "SSD1306",
        "vendor": "Solomon Systech",
        "category": "display",
        "supply_v": "3.0V – 3.6V (abs max 4.0V)",
        "summary": "128x64 monochrome OLED display controller over I2C (addr 0x3C or 0x3D) or SPI. Internal charge pump requires external 1uF flying caps on C1P/C1N and C2P/C2N. Typical draw 12mA at 50% pixels lit, <0.05mA in display-off sleep.",
        "source": "builtin:solomon/ssd1306",
    },
    {
        "part_number": "USBLC6-2SC6",
        "vendor": "STMicroelectronics",
        "category": "protection",
        "supply_v": "5.25V max VBUS clamp",
        "summary": "Ultra-low capacitance (1.8pF) ESD protection array in SOT-23-6 for USB 2.0 D+/D- and VBUS lines (IEC 61000-4-2 +/-15kV air). Place immediately adjacent to USB-C receptacle before routing to MCU.",
        "source": "builtin:st/usblc6-2sc6",
    },
    {
        "part_number": "ME6211C33M5G",
        "vendor": "Microne",
        "category": "regulator",
        "supply_v": "2.0V – 6.0V input -> fixed 3.3V 500mA output",
        "summary": "High-PSRR 500mA low-dropout 3.3V CMOS regulator in SOT-23-5 with 40uA quiescent current and 120mV dropout at 100mA. Requires 1uF ceramic input and output capacitors placed close to VIN/VOUT/GND pins.",
        "source": "builtin:microne/me6211c33",
    },
    {
        "part_number": "BME680",
        "vendor": "Bosch Sensortec",
        "category": "sensor",
        "supply_v": "1.71V – 3.6V (abs max 4.25V)",
        "summary": "4-in-1 environmental gas (VOC), pressure, humidity, and temperature sensor in 3x3mm LGA-8. I2C address 0x76 (SDO=GND) or 0x77 (SDO=VDDIO). Requires 100nF decoupling on VDD and VDDIO.",
        "source": "builtin:bosch/bme680",
    },
]


def _db_path(project_root: Path) -> Path:
    d = project_root / ".tvashter"
    d.mkdir(parents=True, exist_ok=True)
    return d / "datasheets.sqlite3"


def _extract_pdf_text_pure_python(raw: bytes) -> str:
    """Decompress FlateDecode PDF streams and extract Tj/TJ text strings cleanly in pure Python."""
    parts: list[str] = []

    def _pull_text_ops(stream_bytes: bytes) -> None:
        # Match PDF literal strings inside parentheses (...) used by Tj and TJ text operators
        for m in re.finditer(rb"\(([^()\\]{2,}|\\.)+\)", stream_bytes):
            txt = m.group(0)[1:-1].decode("latin-1", errors="ignore")
            txt = txt.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            if any(ch.isalnum() for ch in txt):
                parts.append(txt)

    # 1. Decompress FlateDecode / zlib streams between stream..endstream markers
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, flags=re.DOTALL):
        body = m.group(1)
        for candidate in (body, body.strip()):
            try:
                decompressed = zlib.decompress(candidate)
                _pull_text_ops(decompressed)
                break
            except zlib.error:
                continue
        else:
            _pull_text_ops(body)

    if parts:
        return " ".join(parts)[:32000]

    # 2. Fallback: raw printable ASCII runs inside uncompressed PDF payloads
    chunks = re.findall(rb"[A-Za-z0-9][A-Za-z0-9 _\-\.,:/\(\)\+]{4,}", raw)
    return " ".join(c.decode("ascii", errors="ignore") for c in chunks[:1500])


def _extract_file_text(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() == ".pdf":
        pdftotext_bin = shutil.which("pdftotext")
        if pdftotext_bin:
            try:
                proc = subprocess.run(
                    [pdftotext_bin, str(path), "-"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout[:32000]
            except (OSError, subprocess.SubprocessError):
                pass
        return _extract_pdf_text_pure_python(raw)
    return raw.decode("utf-8", errors="ignore")[:24000]


def index_datasheets(project_root: Path) -> dict[str, Any]:
    """Build or refresh the local SQLite FTS5 datasheet search index."""
    db = _db_path(project_root)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DROP TABLE IF EXISTS datasheets_fts")
        conn.execute(
            "CREATE VIRTUAL TABLE datasheets_fts USING fts5(part_number, vendor, category, supply_v, summary, source)"
        )
        rows = []
        for card in BUILTIN_DATASHEETS:
            rows.append(
                (
                    card["part_number"],
                    card["vendor"],
                    card["category"],
                    card["supply_v"],
                    card["summary"],
                    card["source"],
                )
            )
        ds_dir = project_root / "elec" / "datasheets"
        local_count = 0
        if ds_dir.exists():
            for f in sorted(ds_dir.iterdir()):
                if f.is_file() and f.suffix.lower() in (".txt", ".md", ".pdf"):
                    text = _extract_file_text(f)
                    rows.append((f.stem.upper(), "Local Upload", "datasheet", "", text, f"elec/datasheets/{f.name}"))
                    local_count += 1
        conn.executemany(
            "INSERT INTO datasheets_fts (part_number, vendor, category, supply_v, summary, source) VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "db_path": str(db.relative_to(project_root)),
        "builtin_count": len(BUILTIN_DATASHEETS),
        "local_count": local_count,
        "total_indexed": len(rows),
    }


def search_datasheets(project_root: Path, query: str = "", limit: int = 10) -> list[dict[str, Any]]:
    """Query local SQLite FTS5 datasheet index for pinouts, voltages, I2C addresses, and passives."""
    db = _db_path(project_root)
    if not db.exists():
        index_datasheets(project_root)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        q = query.strip()
        if not q:
            cur = conn.execute(
                "SELECT part_number, vendor, category, supply_v, summary, source FROM datasheets_fts LIMIT ?",
                (limit,),
            )
        else:
            # Sanitize FTS5 query tokens safely
            tokens = re.findall(r"[A-Za-z0-9_\.]+", q)
            fts_q = " OR ".join(f'"{t}"*' for t in tokens) if tokens else '""'
            cur = conn.execute(
                "SELECT part_number, vendor, category, supply_v, summary, source, bm25(datasheets_fts) AS rank "
                "FROM datasheets_fts WHERE datasheets_fts MATCH ? ORDER BY rank LIMIT ?",
                (fts_q, limit),
            )
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
