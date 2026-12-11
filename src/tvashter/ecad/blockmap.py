"""Plain-English Visual Electronics Block Diagram (`elec/block_diagram.yaml`).

Supports two seamless workflows:
  1. ``fast_prototype`` — off-the-shelf dev modules + plain-English jumper wiring guide.
  2. ``custom_pcb`` — integrated SMD custom PCB with LCSC part numbers & JLCPCB fab pack.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..yaml_io import dump_yaml_file, load_yaml_file


def default_block_diagram(project_name: str = "Tvashter Device") -> dict[str, Any]:
    """Return a clean, verified default smart-product electronics architecture."""
    return {
        "ecad": {
            "project_name": project_name,
            "mode": "fast_prototype",  # "fast_prototype" | "custom_pcb"
            "supply_rails": {
                "VBUS_5V": {"voltage_v": 5.0, "max_current_ma": 1000.0},
                "VBAT": {"voltage_v": 3.7, "max_current_ma": 800.0},
                "VCC_3V3": {"voltage_v": 3.3, "max_current_ma": 500.0},
                "GND": {"voltage_v": 0.0, "max_current_ma": 2000.0},
            },
            "usbc_cc_pulldowns_5k1": True,
            "pcb_trace_width_mm": {"power": 0.5, "signal": 0.2},
            "gpio_map": {
                "I2C_SDA": 8,
                "I2C_SCL": 9,
                "STATUS_LED": 48,
                "USER_BUTTON": 0,
                "VBAT_ADC": 4,
            },
            "blocks": [
                {
                    "id": "usb_c_in",
                    "name": "USB-C Power & Data Port",
                    "role": "power_in",
                    "dev_module": "USB-C 16-Pin Breakout Board (with 5.1k CC resistors)",
                    "pcb_part": "GCT USB4105-GF-A",
                    "lcsc": "C165948",
                    "footprint": "Connector_USB:USB_C_Receptacle_GCT_USB4105",
                    "designator": "J1",
                    "voltage_v": 5.0,
                    "max_voltage_v": 5.5,
                    "active_ma": 0.0,
                    "sleep_ma": 0.0,
                    "decoupling_nf": 0,
                    "pos_mm": [4.5, 19.0],
                },
                {
                    "id": "esd_guard",
                    "name": "USB ESD Protection Diode",
                    "role": "protection",
                    "dev_module": "Integrated on USB-C breakout",
                    "pcb_part": "USBLC6-2SC6",
                    "lcsc": "C7519",
                    "footprint": "Package_TO_SOT_SMD:SOT-23-6",
                    "designator": "D1",
                    "voltage_v": 5.0,
                    "max_voltage_v": 5.5,
                    "active_ma": 0.1,
                    "sleep_ma": 0.01,
                    "decoupling_nf": 100,
                    "pos_mm": [10.0, 19.0],
                },
                {
                    "id": "charger_ic",
                    "name": "Li-Ion / LiPo USB-C Battery Charger",
                    "role": "charger",
                    "dev_module": "TP4056 / BQ25620 USB-C Charger Module (500mA)",
                    "pcb_part": "BQ25620 / TP4056",
                    "lcsc": "C16581",
                    "footprint": "Package_SO:SOP-8_3.9x4.9mm_P1.27mm",
                    "designator": "U1",
                    "voltage_v": 5.0,
                    "max_voltage_v": 6.0,
                    "charge_current_ma": 500.0,
                    "active_ma": 1.5,
                    "sleep_ma": 0.05,
                    "decoupling_nf": 100,
                    "pos_mm": [16.0, 11.0],
                },
                {
                    "id": "ldo_3v3",
                    "name": "3.3V Low-Dropout Regulator",
                    "role": "regulator",
                    "dev_module": "ME6211 3.3V 500mA LDO Module",
                    "pcb_part": "ME6211C33M5G-N",
                    "lcsc": "C82942",
                    "footprint": "Package_TO_SOT_SMD:SOT-23-5",
                    "designator": "U2",
                    "voltage_v": 3.7,
                    "output_voltage_v": 3.3,
                    "max_voltage_v": 6.0,
                    "active_ma": 0.1,
                    "sleep_ma": 0.04,
                    "decoupling_nf": 1000,
                    "pos_mm": [22.0, 11.0],
                },
                {
                    "id": "mcu_esp32s3",
                    "name": "ESP32-S3 Wi-Fi + BLE Brain",
                    "role": "mcu",
                    "dev_module": "ESP32-S3-DevKitC / XIAO ESP32-S3",
                    "pcb_part": "ESP32-S3-WROOM-1-N8R2",
                    "lcsc": "C2913202",
                    "footprint": "RF_Module:ESP32-S3-WROOM-1",
                    "designator": "U3",
                    "voltage_v": 3.3,
                    "max_voltage_v": 3.6,
                    "active_ma": 68.0,
                    "sleep_ma": 0.18,
                    "decoupling_nf": 100,
                    "pos_mm": [28.0, 22.0],
                },
                {
                    "id": "co2_sensor",
                    "name": "SCD41 CO2 / Temp / Humidity Sensor",
                    "role": "sensor",
                    "dev_module": "Sensirion SCD41 Qwiic/STEMMA Breakout",
                    "pcb_part": "SCD41-D-R2",
                    "lcsc": "C2891519",
                    "footprint": "Sensor:Sensirion_SCD4x",
                    "designator": "U4",
                    "voltage_v": 3.3,
                    "max_voltage_v": 5.5,
                    "i2c_addr": "0x62",
                    "active_ma": 15.0,
                    "sleep_ma": 0.4,
                    "decoupling_nf": 100,
                    "pos_mm": [36.0, 10.0],
                },
                {
                    "id": "oled_display",
                    "name": "0.96\" SSD1306 I2C OLED Screen",
                    "role": "display",
                    "dev_module": "0.96\" 128x64 I2C OLED Module",
                    "pcb_part": "OLED-096-4PIN-HDR",
                    "lcsc": "C124378",
                    "footprint": "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
                    "designator": "J2",
                    "voltage_v": 3.3,
                    "max_voltage_v": 3.6,
                    "i2c_addr": "0x3C",
                    "active_ma": 12.0,
                    "sleep_ma": 0.05,
                    "decoupling_nf": 100,
                    "pos_mm": [36.0, 28.0],
                },
            ],
            "connections": [
                {"from": "usb_c_in", "to": "esd_guard", "net": "VBUS_5V", "voltage_v": 5.0, "kind": "power", "current_ma": 500.0},
                {"from": "esd_guard", "to": "charger_ic", "net": "VBUS_5V", "voltage_v": 5.0, "kind": "power", "current_ma": 500.0},
                {"from": "charger_ic", "to": "ldo_3v3", "net": "VBAT", "voltage_v": 3.7, "kind": "power", "current_ma": 150.0},
                {"from": "ldo_3v3", "to": "mcu_esp32s3", "net": "VCC_3V3", "voltage_v": 3.3, "kind": "power", "current_ma": 120.0},
                {"from": "ldo_3v3", "to": "co2_sensor", "net": "VCC_3V3", "voltage_v": 3.3, "kind": "power", "current_ma": 20.0},
                {"from": "ldo_3v3", "to": "oled_display", "net": "VCC_3V3", "voltage_v": 3.3, "kind": "power", "current_ma": 15.0},
                {"from": "mcu_esp32s3", "to": "co2_sensor", "net": "I2C_BUS", "voltage_v": 3.3, "kind": "i2c", "pins": "GPIO8 (SDA) / GPIO9 (SCL)"},
                {"from": "mcu_esp32s3", "to": "oled_display", "net": "I2C_BUS", "voltage_v": 3.3, "kind": "i2c", "pins": "GPIO8 (SDA) / GPIO9 (SCL)"},
            ],
        }
    }


def ensure_block_diagram(project_root: Path) -> dict[str, Any]:
    """Ensure ``elec/block_diagram.yaml`` exists and return its parsed dict."""
    elec_dir = project_root / "elec"
    elec_dir.mkdir(parents=True, exist_ok=True)
    path = elec_dir / "block_diagram.yaml"
    if not path.exists():
        manifest = load_yaml_file(project_root / "tvashter.yaml") if (project_root / "tvashter.yaml").exists() else {}
        pname = str(manifest.get("project", {}).get("name", project_root.name))
        doc = default_block_diagram(pname)
        dump_yaml_file(path, doc)
        return doc
    return load_yaml_file(path)


def load_block_diagram(project_root: Path) -> dict[str, Any]:
    """Load (creating default if missing) ``elec/block_diagram.yaml``."""
    return ensure_block_diagram(project_root)


def set_ecad_mode(project_root: Path, mode: str) -> dict[str, Any]:
    """Switch between ``fast_prototype`` (dev modules) and ``custom_pcb`` (production SMD)."""
    if mode not in ("fast_prototype", "custom_pcb"):
        raise ValueError(f"Unsupported ECAD mode {mode!r}; use 'fast_prototype' or 'custom_pcb'.")
    doc = ensure_block_diagram(project_root)
    doc["ecad"]["mode"] = mode
    dump_yaml_file(project_root / "elec" / "block_diagram.yaml", doc)
    return doc


def render_wiring_guide(diagram_doc: dict[str, Any]) -> list[str]:
    """Generate plain-English step-by-step wiring instructions for Fast Prototype Mode."""
    ecad = diagram_doc.get("ecad", {})
    blocks = {b["id"]: b for b in ecad.get("blocks", [])}
    steps: list[str] = []
    for idx, conn in enumerate(ecad.get("connections", []), start=1):
        src = blocks.get(conn["from"], {"name": conn["from"]})
        dst = blocks.get(conn["to"], {"name": conn["to"]})
        pin_note = f" via {conn['pins']}" if conn.get("pins") else ""
        steps.append(
            f"{idx}. Connect {src['name']} → {dst['name']} on net {conn['net']} ({conn.get('voltage_v', 3.3)}V {conn.get('kind', 'signal')}){pin_note}."
        )
    return steps
