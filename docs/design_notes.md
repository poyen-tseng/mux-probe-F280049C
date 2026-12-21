# 設計計算與控制方式

數值來自資料表核算（[TMUX1308](https://www.ti.com/lit/ds/symlink/tmux1308.pdf)、[SN74HC595](https://www.ti.com/lit/ds/symlink/sn74hc595.pdf)、[F28004x](https://www.ti.com/lit/ds/symlink/tms320f280049c.pdf)、[LaunchPad 原理圖](https://www.ti.com/lit/pdf/sprr423)），不是實測值。

## 控制腳位

| 功能 | GPIO | LaunchPad 腳位 |
|---|---|---|
| DATA | GPIO30 | J4.33 |
| CLOCK | GPIO39 | J2.13 |
| LATCH | GPIO23 | J2.12 |
| OE | GPIO34 | J6.52 |

電源取自 J1.1（3.3V），GND 取自 J3.22；5V 不接。

## 24 位元控制字

| 位元 | 用途 |
|---|---|
| b0～b4 | Probe 1：A0、A1、A2、EN-L、EN-H |
| b5～b9 | Probe 2 |
| b10～b14 | Probe 3 |
| b15～b19 | Probe 4 |
| b20～b23 | 未用 |

- 選 CH0～7：A2:A0 = CH mod 8，EN-L = 0、EN-H = 1
- 選 CH8～15：A2:A0 = CH mod 8，EN-L = 1、EN-H = 0
- **全關圖樣**：`0x0C6318`（地址全 0、每組兩個 EN 都是 1）。全 0 會讓每對 MUX 同時導通，不能當初始值。
- 傳送順序：b23 先送、b0 最後送，24 次移位後鎖存。

完整對照：[Bit_Map_A2.csv](data/Bit_Map_A2.csv)、[Channel_Map_A2.csv](data/Channel_Map_A2.csv)、[Pin_Net_A2.csv](data/Pin_Net_A2.csv)

## 切換與上電程序

```mermaid
sequenceDiagram
    participant FW as 韌體
    participant SR as 74HC595
    participant MUX as TMUX1308
    Note over SR,MUX: 上電：OE 由 10k 上拉 → 595 輸出高阻 → EN 上拉＝全關
    FW->>SR: 移入並鎖存 0x0C6318（全關）
    FW->>SR: OE 拉低，輸出生效
    FW->>SR: 1. 關閉該組兩個 EN
    FW->>SR: 2. 改地址 A0～A2
    FW->>SR: 3. 只打開目標 MUX 的 EN
    SR->>MUX: 探棒接到新訊號
```

單顆 TMUX1308 內部有先斷後接，但兩顆之間沒有，所以由韌體的三步驟保證不重疊。

## 主要計算

| 項目 | 計算 | 結果 |
|---|---|---|
| 控制偏壓電流 | 12 條地址線高態 3.3V／10k ＋ 4 條 EN 低態 | 約 5.28 mA |
| EN 上拉延遲 | t = −RC·ln(1 − 1.15/3.3)，R = 10k | 約 4.28 ns/pF |
| MCU→595 高電平 | F28004x VOH ≥ 0.8 × 3.3V，33Ω 串阻壓降 | 2.64V，壓降約 11 mV |
| 去耦 | 每顆 IC 100 nF 0805 ＋ 入口 10 µF | 11 + 1 顆 |

## 上升時間評估

- TMUX1308 在 3.3V 時導通電阻典型 120 Ω。
- 舉例：假設外加負載 15 pF，RC 上升時間約 2.2 × 120 Ω × 15 pF ≈ 3.96 ns；觀察 10 ns 邊緣時，合成後約 10.75 ns。
- 結論：1 MHz 以下波形不受影響；10 ns 邊緣只做定性觀察，不當精確量測。
