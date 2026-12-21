import sys, time, json
from pathlib import Path
from openpyxl import load_workbook

# 需要 CCS_LLM_WIKI_share 專案的 JEV_accel（透過 CCS 讀寫 F280049C 記憶體）
# https://github.com/poyen-tseng/CCS_LLM_WIKI_share
import os
sys.path.insert(0, os.environ.get('JEV_ACCEL_SRC', '../../CCS_LLM_WIKI_share/tools/JEV_accel/src'))
from jev_accel.ccs_client import request
from mso5104 import MSO5104

ALL_OFF_MASK = 0x000C6318
G_TMUX_ADDR = 0xA800

# (excel_row, probe 1..4, ch 0..15, gpio_num or None, label)
GPIO_CHANNELS = [
    # P1 (U1, U2)
    (8,  1,  6,  0, "GPIO0"),
    (9,  1,  7,  4, "GPIO4"),
    (10, 1,  8,  8, "GPIO8"),
    (11, 1,  9, 12, "GPIO12"),
    (12, 1, 10, 16, "GPIO16"),
    (13, 1, 11, 24, "GPIO24"),
    (15, 1, 13, 14, "GPIO14"),
    (16, 1, 14, 28, "GPIO28"),
    # P2 (U3, U4)
    (24, 2,  6,  1, "GPIO1"),
    (25, 2,  7,  5, "GPIO5"),
    (26, 2,  8,  9, "GPIO9"),
    (27, 2,  9, 13, "GPIO13"),
    (28, 2, 10, 17, "GPIO17"),
    (29, 2, 11, 31, "GPIO31"),
    (31, 2, 13, 15, "GPIO15"),
    (32, 2, 14, 29, "GPIO29"),
    (33, 2, 15,  7, "GPIO7"),
    # P3 (U5, U6)
    (40, 3,  6,  2, "GPIO2"),
    (41, 3,  7,  6, "GPIO6"),
    (42, 3,  8, 10, "GPIO10"),
    (43, 3,  9, 40, "GPIO40"),
    (44, 3, 10, 56, "GPIO56"),
    (45, 3, 11, 22, "GPIO22"),
    (46, 3, 12, 59, "GPIO59"),
    (47, 3, 13, 26, "GPIO26"),
    (48, 3, 14, 32, "GPIO32"),
    (49, 3, 15, 25, "GPIO25"),
    # P4 (U7, U8)
    (53, 4,  3,  3, "GPIO3"),
    (54, 4,  4, 11, "GPIO11"),
    (55, 4,  5, 57, "GPIO57"),
    (56, 4,  6, 27, "GPIO27"),
    (57, 4,  7, 33, "GPIO33"),
    (58, 4,  8, 58, "GPIO58"),
]

READONLY_CHANNELS = [
    (63, 4, 13, "XRSn",  3.3),
    (64, 4, 14, "+3.3V", 3.3),
    (65, 4, 15, "GND",   0.0),
]

def make_mask(probe: int, ch: int) -> int:
    # probe 1..4 -> base bit 0, 5, 10, 15
    base = (probe - 1) * 5
    mask = ALL_OFF_MASK
    if ch < 8:
        en_bit = base + 3
        addr = ch
    else:
        en_bit = base + 4
        addr = ch - 8
    mask &= ~(1 << en_bit)
    mask |= (addr << base)
    return mask

class FwDriver:
    def __init__(self):
        r = request({"cmd": "read_mem", "addr": hex(G_TMUX_ADDR), "bits": 16, "count": 17})
        assert r.get("ok"), r
        vals = [int(v, 0) for v in r["values"]]
        magic = vals[0] | (vals[1] << 16)
        assert magic == 0x544D5558, f"Bad magic: {magic:#x}"
        self.seq = vals[6]

    def _trigger(self):
        self.seq = (self.seq + 1) & 0xFFFF
        if self.seq == 0:
            self.seq = 1
        r = request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 6), "bits": 16, "values": [hex(self.seq)]})
        assert r.get("ok"), r
        for _ in range(30):
            rr = request({"cmd": "read_mem", "addr": hex(G_TMUX_ADDR + 7), "bits": 16, "count": 1})
            if int(rr["values"][0], 0) == self.seq:
                return
            time.sleep(0.01)
        raise TimeoutError(f"FW ack timeout for seq={self.seq}")

    def all_off(self):
        request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 8), "bits": 16, "values": ["0x0"]})
        self._trigger()

    def select_channel(self, probe: int, ch: int):
        mask = make_mask(probe, ch)
        lo = mask & 0xFFFF
        hi = (mask >> 16) & 0xFFFF
        request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 2), "bits": 16, "values": [hex(lo), hex(hi)]})
        request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 8), "bits": 16, "values": ["0x1", "0x0"]})
        self._trigger()

    def set_gpio(self, pin: int, state: int):
        # state: 0=INPUT, 1=LOW, 2=HIGH
        request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 14), "bits": 16, "values": [hex(pin), hex(state)]})
        request({"cmd": "write_mem", "addr": hex(G_TMUX_ADDR + 8), "bits": 16, "values": ["0x3"]})
        self._trigger()

def read_vavg4(sc: MSO5104):
    vals = []
    for ch in range(1, 5):
        raw = ""
        for _ in range(3):
            try:
                sc.write(f":MEAS:ITEM? VAVG,CHAN{ch}")
                time.sleep(0.03)
                raw = sc.read()
                break
            except Exception:
                time.sleep(0.05)
        try:
            v = float(raw)
            if abs(v) > 1e6:
                v = float("nan")
        except Exception:
            v = float("nan")
        vals.append(round(v, 3))
    return vals

def main():
    fw = FwDriver()
    sc = MSO5104()
    results = []
    try:
        # Setup MSO5104 for clean 4-channel DC readout
        sc.write(":TRIG:SWE AUTO")
        sc.write(":TIM:MAIN:SCAL 0.0002")
        for ch in range(1, 5):
            sc.write(f":CHAN{ch}:DISP ON")
            sc.write(f":CHAN{ch}:COUP DC")
            sc.write(f":CHAN{ch}:SCAL 1")
            sc.write(f":CHAN{ch}:OFFS -1.5")
        sc.write(":RUN")
        time.sleep(0.5)

        fw.all_off()
        time.sleep(0.15)
        base_off = read_vavg4(sc)
        print("Baseline ALL-OFF Vavg (CH1..4):", base_off)

        # 1. Scan all 33 safe GPIO channels
        for row, probe, ch, gpio, label in GPIO_CHANNELS:
            idx = probe - 1
            fw.select_channel(probe, ch)

            # Drive HIGH
            fw.set_gpio(gpio, 2)
            time.sleep(0.18)
            vh_all = read_vavg4(sc)

            # Drive LOW
            fw.set_gpio(gpio, 1)
            time.sleep(0.18)
            vl_all = read_vavg4(sc)

            # Turn ALL OFF while GPIO is HIGH (verify isolation!)
            fw.set_gpio(gpio, 2)
            fw.all_off()
            time.sleep(0.18)
            voff_all = read_vavg4(sc)

            # Restore GPIO to INPUT (Hi-Z)
            fw.set_gpio(gpio, 0)

            vh = vh_all[idx]
            vl = vl_all[idx]
            voff = voff_all[idx]
            other_max = max(abs(vh_all[i]) for i in range(4) if i != idx)

            passed = (vh >= 2.7) and (vl <= 0.35) and (voff <= 0.35) and (other_max <= 0.35)
            status = "PASS" if passed else "FAIL"
            rec = {
                "row": row, "probe": f"P{probe}", "ch": ch, "label": label,
                "vh": vh, "vl": vl, "voff": voff, "other_max": round(other_max, 3),
                "vh_all": vh_all, "vl_all": vl_all, "voff_all": voff_all, "status": status
            }
            results.append(rec)
            print(f"{status:4s} | P{probe} CH{ch:02d} ({label:6s}) | H={vh:5.2f}V L={vl:5.2f}V OFF={voff:5.2f}V | xtalk_max={other_max:4.2f}V")

        # 2. Read-only P4 channels (XRSn, +3.3V, GND)
        for row, probe, ch, label, exp in READONLY_CHANNELS:
            idx = probe - 1
            fw.select_channel(probe, ch)
            time.sleep(0.18)
            von_all = read_vavg4(sc)
            fw.all_off()
            time.sleep(0.18)
            voff_all = read_vavg4(sc)
            von = von_all[idx]
            voff = voff_all[idx]
            other_max = max(abs(von_all[i]) for i in range(4) if i != idx)
            ok = (abs(von - exp) <= 0.5) and (voff <= 0.35) and (other_max <= 0.35)
            status = "PASS" if ok else "FAIL"
            rec = {
                "row": row, "probe": f"P{probe}", "ch": ch, "label": label,
                "vh": von, "vl": None, "voff": voff, "other_max": round(other_max, 3),
                "status": status, "readonly": True
            }
            results.append(rec)
            print(f"{status:4s} | P{probe} CH{ch:02d} ({label:6s}) | ON={von:5.2f}V (exp {exp:.1f}V) OFF={voff:5.2f}V | xtalk_max={other_max:4.2f}V")

        fw.all_off()
    finally:
        sc.close()

    # Save JSON report
    out_json = Path("auto_scan_gpio_results.json")
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    # Update Excel workbook
    xlsx = Path("TMUX1308_A2_test_log.xlsx")
    wb = load_workbook(xlsx)
    s1 = wb["逐路紀錄"]
    for rec in results:
        r = rec["row"]
        if rec.get("readonly"):
            s1.cell(r, 8).value = rec["vh"]
            s1.cell(r, 9).value = rec["vh"]
            s1.cell(r, 10).value = rec["voff"]
            s1.cell(r, 11).value = f"MSO5104 四通道自動掃描：選通={rec['vh']:.2f} V，全關={rec['voff']:.2f} V，他路最大串擾={rec['other_max']:.2f} V。"
            s1.cell(r, 12).value = "通過" if rec["status"] == "PASS" else "異常"
        else:
            s1.cell(r, 8).value = "0 / 3.3"
            s1.cell(r, 9).value = f"{rec['vl']:.2f} / {rec['vh']:.2f}"
            s1.cell(r, 10).value = rec["voff"]
            s1.cell(r, 11).value = f"MSO5104 四通道自動掃描：H={rec['vh']:.2f} V、L={rec['vl']:.2f} V、全關(輸入H)={rec['voff']:.2f} V、他路最大串擾={rec['other_max']:.2f} V。"
            s1.cell(r, 12).value = "通過" if rec["status"] == "PASS" else "異常"
    wb.save(xlsx)

    n_pass = sum(1 for x in results if x["status"] == "PASS")
    print(f"\n=== SUMMARY: {n_pass}/{len(results)} PASS ===")

if __name__ == "__main__":
    main()
