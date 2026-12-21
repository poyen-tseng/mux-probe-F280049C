# F280049C 四探棒示波器多工器（4 層 PCB）

> 讓 AI agent 用 4 根 GPIO 自動切換示波器探棒要量 LaunchPad 的哪一支腳，不用再手動移探棒。

![成品疊在 F280049C LaunchPad 上](images/photos/board_on_launchpad.jpg)

| 成品正面 | 成品背面 | PCB 佈線圖 |
|---|---|---|
| ![成品正面](images/photos/board_top.jpg) | ![成品背面](images/photos/board_bottom.jpg) | ![PCB 佈線圖](images/pcb_top.png) |

## 專案動機

開發 TI F280049C 數位控制器時（[相關專案：CCS_LLM_WIKI_share](https://github.com/poyen-tseng/CCS_LLM_WIKI_share)），每次測試都要手動把示波器探棒移到不同腳位。先評估市售方案（預算 NT$5,000、訊號 1 MHz 以下、切換延遲可接受 1 秒）後，決定自己設計一塊疊在 LaunchPad 上的多工器板：探棒固定接在板子上，由程式決定每支探棒要連到哪一個訊號。

## 規格

| 項目 | 內容 |
|---|---|
| 目標板 | TI LAUNCHXL-F280049C，直接對插 J1～J8 排母，疊在 LaunchPad 上方 |
| 通道 | 4 組探棒 × 每組 16 選 1 = 64 個位置（61 個訊號 + 3.3V／GND／XRSn 參考） |
| 切換元件 | 8 × TI TMUX1308（8:1 類比多工器），每組 2 顆共用輸出 |
| 控制 | 3 × SN74HC595 串接成 24 位元移位暫存器，只用 4 根 GPIO（DATA／CLK／LATCH／OE） |
| 電源 | LaunchPad 3.3V，訊號範圍 0～3.3V |
| 量測頻寬目標 | 1 MHz 以下波形；10 ns 邊緣只做定性觀察 |
| 板子 | 4 層（Top／GND／+3V3／Bottom），54.61 × 99.95 mm，板厚 1.6 mm |
| 製程 | 最細線寬／間距 10／6 mil，0.3 mm 過孔全蓋阻焊，JLCPCB 製作 |
| 元件數 | 62 個 |

## 系統架構

```mermaid
flowchart LR
    MCU["F280049C LaunchPad<br/>GPIO30 / 39 / 23 / 34"] -->|DATA CLK LATCH OE| SR["3 × 74HC595<br/>24-bit 串接"]
    SR -->|A0-A2, EN-L, EN-H| G1["Probe 1<br/>2 × TMUX1308"]
    SR -->|A0-A2, EN-L, EN-H| G2["Probe 2<br/>2 × TMUX1308"]
    SR -->|A0-A2, EN-L, EN-H| G3["Probe 3<br/>2 × TMUX1308"]
    SR -->|A0-A2, EN-L, EN-H| G4["Probe 4<br/>2 × TMUX1308"]
    PINS["LaunchPad 61 支訊號腳"] --> G1 & G2 & G3 & G4
    G1 --> P1((探棒 1))
    G2 --> P2((探棒 2))
    G3 --> P3((探棒 3))
    G4 --> P4((探棒 4))
```

- 每組：CH0～7 接 MUX-L、CH8～15 接 MUX-H，兩顆的輸出接在一起連到探棒；控制程序保證兩顆不會同時導通。
- 切換流程：先關閉兩個 EN → 改地址 → 只打開目標那顆（先斷後接）。
- 上電時 OE 由 10k 上拉，保持全部關閉，直到程式鎖存完整的「全關」圖樣（`0x0C6318`）。

完整原理圖（6 頁，不用裝 Altium 也能看）：[docs/schematic.pdf](docs/schematic.pdf)。詳細計算見 [docs/design_notes.md](docs/design_notes.md)，腳位對照見 [docs/data/](docs/data/)。

## 設計驗證

| 檢查 | 結果 |
|---|---|
| ERC（原理圖電氣規則檢查） | 0 錯誤（4 個預期警告：控制訊號由外部 LaunchPad 驅動） |
| 原理圖對 PCB 一致性 | 62／62 元件一致 |
| DRC（PCB 設計規則檢查） | 0 違規，[報告](docs/DRC_report.html) |
| 疊構 | 套用 JLCPCB JLC04161H-7628，實算板厚 1.59 mm |
| 機構 | 1:1 列印後實物比對 LaunchPad 排針位置 |
| 製造檔 | 通過 JLCPCB 製程能力檢查；板框遺漏被退件後補上，解析 Gerber 確認閉合再重送（見下方「學到的事」） |

## 實測結果

用[測試韌體](firmware/main.c)＋[自動掃描程式](test/auto_scan_gpio.py)讓 F280049C 逐路切換，Rigol MSO5104 四通道同時讀值。

| 測試項目 | 方法 | 結果 |
|---|---|---|
| 短路／連通 | 斷電量 3V3 對地、GND 與電源連通 | 無短路 ✓ |
| 限流上電 | 3 V、限流 10 mA，量 OE 與 8 個 EN | 全部 2.99～3.00 V ✓ |
| 通道切換（直流） | 已測 36 路：拉高、拉低、全關，同時讀其他 3 支探棒 | **29 路通過**：3.3V 經多工器讀 3.20～3.29 V，其他探棒 ≤ 0.08 V；7 路因焊接損壞 |
| 100 Hz 方波 | ePWM → P1 CH07 → 示波器 | 100.00 Hz、50.000%、3.34 V ✓ |
| 1 MHz 方波、上升時間 | — | 未測 |

![100 Hz 方波經多工器](images/test/scope_100Hz_P1_CH07.png)

**7 路異常**：P4 的 CH03～07 與 P1／P2 的 CH14，原因是手工焊接時把 IC 燒壞。這也印證了選 TMUX1308 的理由：壞掉時只要換那一顆 MUX，不必換掉整個交換矩陣。

完整報告（逐項數據、異常分析）：[docs/test_report.md](docs/test_report.md)

## 設計演進

這塊板子是第 3 個方案。前兩個方案的比較與取捨見 [docs/design_journey.md](docs/design_journey.md)：

1. **CH446X 交叉點矩陣**：72 選 4，彈性最大；但購買管道少，而且燒壞一條路徑就得換掉整顆 IC
2. **繼電器**：壞了只換一顆，但 61 選 4 需要上百顆，面積放不下、成本太高
3. **TMUX1308 + 74HC595（本板）**：壞了只換那一顆 MUX，面積小、成本低、好取得

## 學到的事

- **板框層要確認有內容**：第一次送 JLCPCB 被退件，原因是「there is no board outline」。檢查後發現板框 Gerber 是空檔，改在 Mechanical 1 畫閉合板框，並解析 Gerber 確認 4 段線閉合、尺寸 54.610 × 99.949 mm 後才重送。
- **晶片腳太密，腳與腳之間的綠漆做不出來**：TMUX1308 的腳距只有 0.65 mm，兩個焊盤之間剩下的綠漆條（防焊橋）比 JLC 能做的最小寬度 0.10 mm 還窄，做出來也會剝落。所以改成整排焊盤一起露出銅、不留綠漆（整排開窗），並在設計規則檢查中排除這一項。
- **從 2 層改成 4 層**：先完成了 2 層佈線版，但 64 條訊號線把 GND 與 VCC 平面切得很碎，回流路徑被打斷，容易造成通道之間的串擾。改成內層整片 GND 與 +3V3 平面的 4 層板後，每條訊號都有完整的回流平面。另外試過把 TMUX 轉 ±45° 縮短走線，但仍有 4～12 條佈不通，最後保留正交擺放。

## 開發方式

本專案從設計到測試都與 AI agent 協作：設計階段透過 Altium MCP（讓 AI 直接操作 Altium Designer 的介面）建立原理圖、擺件、佈線與檢查；測試階段由 AI 撰寫韌體與掃描程式，控制 F280049C 和示波器自動量測。

- **我負責**：需求定義、方案選擇（CH446X／繼電器／TMUX1308 的取捨）、腳位分配、規格決策、2 層改 4 層的判斷、1:1 機構比對、焊接組裝、實板接線與量測判讀
- **AI agent 協助**：原理圖繪製、PCB 佈線、DRC／ERC 檢查、製造檔輸出、測試韌體與自動掃描程式、測試紀錄整理

## 檔案結構

```
hardware/       Altium 專案（6 張原理圖、4 層 PCB、自建元件庫）
fabrication/    Gerber＋鑽孔檔（可直接上傳板廠）、製造圖 PDF、BOM
firmware/       F280049C 測試韌體（安全開機、全關初始化、24 位元移位控制）
test/           自動掃描程式、示波器控制程式
docs/           原理圖 PDF、測試報告、設計計算、設計演進、DRC 報告、腳位對照表
images/         成品照片、PCB 圖、示波器截圖
```

用 Altium Designer 開啟 `hardware/F280049C_TMUX1308_A2_4L.PrjPcb` 即可，專案內都是相對路徑。

## 已知限制

- 排針與探棒接點的實際料號尚未寫入 BOM（封裝已用 1:1 列印對實物確認）。
- 未做阻抗控制；訊號 ≤ 1 MHz，不需要。
- 64 路中有 26 路未測，1 MHz 波形與上升時間未量測。
- 這塊板有 7 路因焊接時 IC 過熱損壞而不通，需更換對應的 MUX。
- GPIO18（J4.32）依設計決策保留未接。
