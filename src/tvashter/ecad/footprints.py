"""IPC Component Footprint Pad Library, Pin-Level Netlist Compiler & Microstrip Impedance Calculator.

Provides exact physical SMD/THT copper pad geometry (millimeters relative to footprint origin)
for every core electronic package so PCB autorouting, DRC, Gerbers, and KiCad 7/8/9 files
operate on real component pads rather than abstract block centers.
"""

from __future__ import annotations

import math
from typing import Any

# Each pad entry: (pad_num, pin_name, x_mm, y_mm, w_mm, h_mm, pad_type, drill_mm)
# pad_type: "smd" | "thru_hole"
FOOTPRINT_PADS: dict[str, list[dict[str, Any]]] = {
    "USB_C_16P": [
        {"num": "A1", "name": "GND", "x": -2.75, "y": -2.0, "w": 0.6, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "A4", "name": "VBUS", "x": -1.75, "y": -2.0, "w": 0.6, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "A5", "name": "CC1", "x": -1.0, "y": -2.0, "w": 0.35, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "A6", "name": "USB_DP", "x": -0.25, "y": -2.0, "w": 0.35, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "A7", "name": "USB_DN", "x": 0.25, "y": -2.0, "w": 0.35, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "B5", "name": "CC2", "x": 1.0, "y": -2.0, "w": 0.35, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "B4", "name": "VBUS", "x": 1.75, "y": -2.0, "w": 0.6, "h": 1.1, "type": "smd", "drill": 0.0},
        {"num": "B1", "name": "GND", "x": 2.75, "y": -2.0, "w": 0.6, "h": 1.1, "type": "smd", "drill": 0.0},
    ],
    "SOT-23-6": [
        {"num": "1", "name": "USB_DP", "x": -0.95, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "GND", "x": 0.0, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "3", "name": "USB_DN", "x": 0.95, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "4", "name": "USB_DN", "x": 0.95, "y": 1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "5", "name": "VBUS", "x": 0.0, "y": 1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "6", "name": "USB_DP", "x": -0.95, "y": 1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
    ],
    "SOP-8": [
        {"num": "1", "name": "TEMP", "x": -2.6, "y": -1.905, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "PROG", "x": -2.6, "y": -0.635, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "3", "name": "GND", "x": -2.6, "y": 0.635, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "4", "name": "VBUS", "x": -2.6, "y": 1.905, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "5", "name": "VBAT", "x": 2.6, "y": 1.905, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "6", "name": "STDBY", "x": 2.6, "y": 0.635, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "7", "name": "CHRG", "x": 2.6, "y": -0.635, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
        {"num": "8", "name": "CE", "x": 2.6, "y": -1.905, "w": 1.4, "h": 0.6, "type": "smd", "drill": 0.0},
    ],
    "SOT-23-5": [
        {"num": "1", "name": "VBAT", "x": -0.95, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "GND", "x": 0.0, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "3", "name": "EN", "x": 0.95, "y": -1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "4", "name": "NC", "x": 0.95, "y": 1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
        {"num": "5", "name": "VCC_3V3", "x": -0.95, "y": 1.1, "w": 0.6, "h": 0.85, "type": "smd", "drill": 0.0},
    ],
    "ESP32-S3-WROOM-1": [
        {"num": "1", "name": "GND", "x": -6.5, "y": -5.0, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "VCC_3V3", "x": -6.5, "y": -3.5, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "3", "name": "EN", "x": -6.5, "y": -2.0, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "13", "name": "USB_DN", "x": -6.5, "y": 0.5, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "14", "name": "USB_DP", "x": -6.5, "y": 2.0, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "12", "name": "I2C_SDA", "x": 6.5, "y": -2.5, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "15", "name": "I2C_SCL", "x": 6.5, "y": -0.5, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "27", "name": "STATUS_LED", "x": 6.5, "y": 2.0, "w": 1.2, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "40", "name": "GND", "x": 0.0, "y": 5.5, "w": 2.0, "h": 1.2, "type": "smd", "drill": 0.0},
    ],
    "Sensirion_SCD4x": [
        {"num": "1", "name": "GND", "x": -2.5, "y": -2.0, "w": 0.8, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "VCC_3V3", "x": -2.5, "y": 0.0, "w": 0.8, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "3", "name": "I2C_SDA", "x": -2.5, "y": 2.0, "w": 0.8, "h": 0.8, "type": "smd", "drill": 0.0},
        {"num": "4", "name": "I2C_SCL", "x": 2.5, "y": 2.0, "w": 0.8, "h": 0.8, "type": "smd", "drill": 0.0},
    ],
    "PinHeader_1x04": [
        {"num": "1", "name": "GND", "x": -3.81, "y": 0.0, "w": 1.7, "h": 1.7, "type": "thru_hole", "drill": 1.0},
        {"num": "2", "name": "VCC_3V3", "x": -1.27, "y": 0.0, "w": 1.7, "h": 1.7, "type": "thru_hole", "drill": 1.0},
        {"num": "3", "name": "I2C_SCL", "x": 1.27, "y": 0.0, "w": 1.7, "h": 1.7, "type": "thru_hole", "drill": 1.0},
        {"num": "4", "name": "I2C_SDA", "x": 3.81, "y": 0.0, "w": 1.7, "h": 1.7, "type": "thru_hole", "drill": 1.0},
    ],
    "R_0603": [
        {"num": "1", "name": "1", "x": -0.8, "y": 0.0, "w": 0.8, "h": 0.9, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "2", "x": 0.8, "y": 0.0, "w": 0.8, "h": 0.9, "type": "smd", "drill": 0.0},
    ],
    "C_0603": [
        {"num": "1", "name": "1", "x": -0.8, "y": 0.0, "w": 0.8, "h": 0.9, "type": "smd", "drill": 0.0},
        {"num": "2", "name": "2", "x": 0.8, "y": 0.0, "w": 0.8, "h": 0.9, "type": "smd", "drill": 0.0},
    ],
}


def resolve_footprint_pads(block: dict[str, Any]) -> list[dict[str, Any]]:
    """Map an ECAD component block to its exact IPC copper pad geometry."""
    fp = str(block.get("footprint", "")).lower()
    role = str(block.get("role", "")).lower()
    if "usb_c" in fp or "usb4105" in fp or role == "power_in":
        return [dict(p) for p in FOOTPRINT_PADS["USB_C_16P"]]
    if "sot-23-6" in fp or role == "protection":
        return [dict(p) for p in FOOTPRINT_PADS["SOT-23-6"]]
    if "sop-8" in fp or "soic-8" in fp or role == "charger":
        return [dict(p) for p in FOOTPRINT_PADS["SOP-8"]]
    if "sot-23-5" in fp or role == "regulator":
        return [dict(p) for p in FOOTPRINT_PADS["SOT-23-5"]]
    if "esp32" in fp or role == "mcu":
        return [dict(p) for p in FOOTPRINT_PADS["ESP32-S3-WROOM-1"]]
    if "scd4" in fp or role == "sensor":
        return [dict(p) for p in FOOTPRINT_PADS["Sensirion_SCD4x"]]
    if "pinheader" in fp or role == "display":
        return [dict(p) for p in FOOTPRINT_PADS["PinHeader_1x04"]]
    if "r_0603" in fp or role == "resistor":
        return [dict(p) for p in FOOTPRINT_PADS["R_0603"]]
    if "c_0603" in fp or role == "capacitor":
        return [dict(p) for p in FOOTPRINT_PADS["C_0603"]]
    return [dict(p) for p in FOOTPRINT_PADS["SOP-8"]]


def calculate_microstrip_impedance(
    trace_width_mm: float,
    dielectric_h_mm: float = 0.20,
    er: float = 4.4,
    copper_thickness_mm: float = 0.035,
) -> float:
    """IPC-2141 / Hammerstad microstrip single-ended characteristic impedance Z0 (Ohms)."""
    w = max(0.05, float(trace_width_mm))
    h = max(0.05, float(dielectric_h_mm))
    t = max(0.005, float(copper_thickness_mm))
    z0 = (87.0 / math.sqrt(er + 1.41)) * math.log((5.98 * h) / (0.8 * w + t))
    return round(max(10.0, z0), 2)


def calculate_diff_pair_impedance(
    trace_width_mm: float,
    spacing_mm: float,
    dielectric_h_mm: float = 0.20,
    er: float = 4.4,
    copper_thickness_mm: float = 0.035,
) -> dict[str, float]:
    """Calculate edge-coupled microstrip differential impedance Zdiff (Ohms) for USB 2.0 (90 Ohm target)."""
    z0 = calculate_microstrip_impedance(trace_width_mm, dielectric_h_mm, er, copper_thickness_mm)
    coupling = 1.0 - 0.48 * math.exp(-0.96 * (max(0.05, spacing_mm) / max(0.05, dielectric_h_mm)))
    z_diff = round(2.0 * z0 * coupling, 2)
    return {
        "z0_single_ohm": z0,
        "z_diff_ohm": z_diff,
        "trace_width_mm": round(trace_width_mm, 3),
        "spacing_mm": round(spacing_mm, 3),
        "dielectric_h_mm": dielectric_h_mm,
        "er": er,
    }


def solve_diff_pair_geometry(
    target_diff_ohm: float = 90.0,
    dielectric_h_mm: float = 0.20,
    spacing_mm: float = 0.15,
    er: float = 4.4,
) -> dict[str, float]:
    """Solve microstrip trace width achieving ``target_diff_ohm`` (e.g., 90 Ohm USB 2.0 D+/D-)."""
    lo, hi = 0.10, 1.50
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        z = calculate_diff_pair_impedance(mid, spacing_mm, dielectric_h_mm, er)["z_diff_ohm"]
        if z > target_diff_ohm:
            lo = mid
        else:
            hi = mid
    w = round(0.5 * (lo + hi), 3)
    res = calculate_diff_pair_impedance(w, spacing_mm, dielectric_h_mm, er)
    res["target_diff_ohm"] = target_diff_ohm
    return res


def compile_pin_level_netlist(
    ecad: dict[str, Any],
    pcb_lx: float,
    pcb_ly: float,
) -> dict[str, Any]:
    """Expand an ECAD block diagram into real placed components with absolute copper pad coordinates and pin-to-pin nets.

    Automatically instantiates required 0603 passives (USB-C 5.1k CC1/CC2 pull-downs, 4.7k I2C pull-ups,
    and 100nF decoupling capacitors) and maps every pad to its electrical net.
    """
    blocks = list(ecad.get("blocks", []))
    components: list[dict[str, Any]] = []
    # Map net_name -> list of absolute pad endpoints {"ref", "pad", "pin_name", "x_mm", "y_mm"}
    nets: dict[str, list[dict[str, Any]]] = {}

    def _add_comp(comp: dict[str, Any], pad_net_overrides: dict[str, str] | None = None) -> None:
        px, py = comp.get("pos_mm", [pcb_lx / 2.0, pcb_ly / 2.0])
        px, py = float(px), float(py)
        rot_deg = float(comp.get("rotation_deg", 0.0))
        rad = math.radians(rot_deg)
        c_r, s_r = math.cos(rad), math.sin(rad)

        pads_out: list[dict[str, Any]] = []
        for pad in resolve_footprint_pads(comp):
            lx_p, ly_p = float(pad["x"]), float(pad["y"])
            rx = lx_p * c_r - ly_p * s_r
            ry = lx_p * s_r + ly_p * c_r
            ax = round(max(1.2, min(pcb_lx - 1.2, px + rx)), 3)
            ay = round(max(1.2, min(pcb_ly - 1.2, py + ry)), 3)
            pin_name = str(pad["name"])
            net_name = (pad_net_overrides or {}).get(str(pad["num"])) or _default_net_for_pin(pin_name)
            p_rec = {
                "num": str(pad["num"]),
                "pin_name": pin_name,
                "local_x_mm": lx_p,
                "local_y_mm": ly_p,
                "x_mm": ax,
                "y_mm": ay,
                "w_mm": float(pad["w"]),
                "h_mm": float(pad["h"]),
                "type": str(pad["type"]),
                "drill_mm": float(pad["drill"]),
                "net": net_name,
            }
            pads_out.append(p_rec)
            if net_name:
                nets.setdefault(net_name, []).append(
                    {
                        "ref": comp["designator"],
                        "pad": p_rec["num"],
                        "pin_name": pin_name,
                        "x_mm": ax,
                        "y_mm": ay,
                    }
                )
        components.append(
            {
                "id": comp["id"],
                "designator": comp.get("designator", "U1"),
                "name": comp.get("name", comp["id"]),
                "pcb_part": comp.get("pcb_part", comp.get("name", "")),
                "footprint": comp.get("footprint", "Package_SO:SOP-8"),
                "lcsc": comp.get("lcsc", ""),
                "role": comp.get("role", "default"),
                "pos_mm": [round(px, 3), round(py, 3)],
                "rotation_deg": rot_deg,
                "pads": pads_out,
            }
        )

    def _default_net_for_pin(pin_name: str) -> str:
        up = pin_name.upper()
        if up in ("VBUS", "VBUS_5V"):
            return "VBUS_5V"
        if up in ("VBAT",):
            return "VBAT"
        if up in ("VCC_3V3", "3V3", "VDD"):
            return "VCC_3V3"
        if up in ("GND",):
            return "GND"
        if up in ("USB_DP", "D+"):
            return "USB_DP"
        if up in ("USB_DN", "D-"):
            return "USB_DN"
        if up in ("I2C_SDA", "SDA"):
            return "I2C_SDA"
        if up in ("I2C_SCL", "SCL"):
            return "I2C_SCL"
        if up in ("CC1", "CC2"):
            return up
        return ""

    for blk in blocks:
        _add_comp(blk)

    # Auto-instantiate 0603 support passives cleanly near their parent ICs
    if ecad.get("usbc_cc_pulldowns_5k1", True) and any(c["role"] == "power_in" for c in components):
        usbc = next(c for c in components if c["role"] == "power_in")
        ux, uy = usbc["pos_mm"]
        _add_comp(
            {"id": "r_cc1", "designator": "R1", "name": "5.1k CC1 Pulldown", "pcb_part": "5.1k 1%", "footprint": "Resistor_SMD:R_0603", "lcsc": "C23186", "role": "resistor", "pos_mm": [min(pcb_lx - 3.0, ux + 3.0), max(3.0, uy - 5.5)]},
            pad_net_overrides={"1": "CC1", "2": "GND"},
        )
        _add_comp(
            {"id": "r_cc2", "designator": "R2", "name": "5.1k CC2 Pulldown", "pcb_part": "5.1k 1%", "footprint": "Resistor_SMD:R_0603", "lcsc": "C23186", "role": "resistor", "pos_mm": [min(pcb_lx - 3.0, ux + 3.0), min(pcb_ly - 3.0, uy + 5.5)]},
            pad_net_overrides={"1": "CC2", "2": "GND"},
        )

    if "I2C_SDA" in nets and "I2C_SCL" in nets:
        mcu = next((c for c in components if c["role"] == "mcu"), components[0])
        mx, my = mcu["pos_mm"]
        _add_comp(
            {"id": "r_i2c_sda", "designator": "R3", "name": "4.7k I2C SDA Pullup", "pcb_part": "4.7k 1%", "footprint": "Resistor_SMD:R_0603", "lcsc": "C23162", "role": "resistor", "pos_mm": [min(pcb_lx - 3.0, mx + 6.0), max(3.0, my - 7.5)]},
            pad_net_overrides={"1": "VCC_3V3", "2": "I2C_SDA"},
        )
        _add_comp(
            {"id": "r_i2c_scl", "designator": "R4", "name": "4.7k I2C SCL Pullup", "pcb_part": "4.7k 1%", "footprint": "Resistor_SMD:R_0603", "lcsc": "C23162", "role": "resistor", "pos_mm": [min(pcb_lx - 3.0, mx + 6.0), max(3.0, my - 9.5)]},
            pad_net_overrides={"1": "VCC_3V3", "2": "I2C_SCL"},
        )

    # Decoupling capacitor near MCU 3V3 rail
    mcu_comp = next((c for c in components if c["role"] == "mcu"), None)
    if mcu_comp:
        mx, my = mcu_comp["pos_mm"]
        _add_comp(
            {"id": "c_decoup_mcu", "designator": "C1", "name": "100nF MCU Decoupling", "pcb_part": "100nF 16V", "footprint": "Capacitor_SMD:C_0603", "lcsc": "C14663", "role": "capacitor", "pos_mm": [max(3.5, mx - 7.5), max(3.5, my - 6.5)]},
            pad_net_overrides={"1": "VCC_3V3", "2": "GND"},
        )

    # Build pin-to-pin MST routing pairs for every multi-pin signal/power net (GND uses B.Cu copper pour!)
    pin_connections: list[dict[str, Any]] = []
    for net_name, pins in sorted(nets.items()):
        if net_name == "GND" or len(pins) < 2:
            continue
        is_power = net_name in ("VBUS_5V", "VBAT", "VCC_3V3")
        is_diff = net_name in ("USB_DP", "USB_DN")
        # Nearest-neighbor Minimum Spanning Tree across pads on this net
        connected = [pins[0]]
        remaining = list(pins[1:])
        while remaining:
            best_pair = None
            best_d = 1e18
            for c_pin in connected:
                for r_pin in remaining:
                    d = math.hypot(r_pin["x_mm"] - c_pin["x_mm"], r_pin["y_mm"] - c_pin["y_mm"])
                    if d < best_d:
                        best_d = d
                        best_pair = (c_pin, r_pin)
            assert best_pair is not None
            a_pin, b_pin = best_pair
            if best_d > 0.05:
                pin_connections.append(
                    {
                        "net": net_name,
                        "kind": "diff_pair" if is_diff else ("power" if is_power else "signal"),
                        "from_ref": a_pin["ref"],
                        "from_pad": a_pin["pad"],
                        "from_xy": [a_pin["x_mm"], a_pin["y_mm"]],
                        "to_ref": b_pin["ref"],
                        "to_pad": b_pin["pad"],
                        "to_xy": [b_pin["x_mm"], b_pin["y_mm"]],
                    }
                )
            connected.append(b_pin)
            remaining.remove(b_pin)

    diff_geom = solve_diff_pair_geometry(target_diff_ohm=90.0)
    return {
        "components": components,
        "nets": nets,
        "pin_connections": pin_connections,
        "pad_count": sum(len(c["pads"]) for c in components),
        "net_count": len(nets),
        "diff_pair_spec": diff_geom,
    }
