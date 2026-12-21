#include "F28x_Project.h"

/*
 * TMUX1308 A2 (FAB_4) Safe-Boot & Automated Channel Test Firmware
 *
 * Control pins (ONLY pins driven at boot):
 *   SR_DATA  = GPIO30 (J4.33)
 *   SR_CLK   = GPIO39 (J2.13)
 *   SR_LATCH = GPIO23 (J2.12, AGPIO: GPAAMSEL.GPIO23 cleared)
 *   SR_OE_N  = GPIO34 (J6.52, active LOW, boot HIGH)
 */

#define TMUX_ALL_OFF_MASK  0x000C6318UL
#define TMUX_MAGIC         0x544D5558UL

typedef struct {
    Uint32 magic;           /* +0x00: 0x544D5558 */
    Uint32 req_mask24;      /* +0x02: requested 24-bit SR mask */
    Uint32 applied_mask24;  /* +0x04: last applied 24-bit SR mask */
    Uint16 cmd_seq;         /* +0x06: increment to execute command */
    Uint16 ack_seq;         /* +0x07: mirrors cmd_seq after execution */
    Uint16 cmd_mode;        /* +0x08: 0=ALL_OFF, 1=APPLY_MASK, 2=DIRECT_PINS, 3=TEST_GPIO */
    Uint16 req_oe;          /* +0x09: 1=OE HIGH (disabled), 0=OE LOW (enabled) */
    Uint16 applied_oe;      /* +0x0A: current OE state */
    Uint16 req_pin_bits;    /* +0x0B: mode 2 direct 4-pin bits */
    Uint16 heartbeat;       /* +0x0C: increments in main loop */
    Uint16 boot_count;      /* +0x0D: 1 after safe init */
    Uint16 req_gpio;        /* +0x0E: mode 3 target GPIO number (0..59) */
    Uint16 req_gpio_state;  /* +0x0F: mode 3: 0=INPUT(Hi-Z), 1=OUT_LOW, 2=OUT_HIGH */
    Uint16 test_status;     /* +0x10: 0=OK, 1=BLOCKED_PROTECTED_PIN */
} TmuxCtrl_t;

volatile TmuxCtrl_t g_tmux;

static void SetPin_DATA(Uint16 v)  { if (v) GpioDataRegs.GPASET.bit.GPIO30 = 1; else GpioDataRegs.GPACLEAR.bit.GPIO30 = 1; }
static void SetPin_CLK(Uint16 v)   { if (v) GpioDataRegs.GPBSET.bit.GPIO39 = 1; else GpioDataRegs.GPBCLEAR.bit.GPIO39 = 1; }
static void SetPin_LATCH(Uint16 v) { if (v) GpioDataRegs.GPASET.bit.GPIO23 = 1; else GpioDataRegs.GPACLEAR.bit.GPIO23 = 1; }
static void SetPin_OE(Uint16 v)    { if (v) GpioDataRegs.GPBSET.bit.GPIO34 = 1; else GpioDataRegs.GPBCLEAR.bit.GPIO34 = 1; }

static void ShiftDelay(void) { DELAY_US(5); }

static void ShiftOut24(Uint32 mask24)
{
    int16 i;
    SetPin_LATCH(0);
    SetPin_CLK(0);
    ShiftDelay();
    for (i = 23; i >= 0; i--)
    {
        SetPin_DATA((Uint16)((mask24 >> i) & 1UL));
        ShiftDelay();
        SetPin_CLK(1);
        ShiftDelay();
        SetPin_CLK(0);
        ShiftDelay();
    }
    SetPin_DATA(0);
    ShiftDelay();
    SetPin_LATCH(1);
    ShiftDelay();
    SetPin_LATCH(0);
    ShiftDelay();
}

static void InitControlPinsSafe(void)
{
    EALLOW;
    GpioDataRegs.GPBSET.bit.GPIO34   = 1;
    GpioDataRegs.GPACLEAR.bit.GPIO30 = 1;
    GpioDataRegs.GPBCLEAR.bit.GPIO39 = 1;
    GpioDataRegs.GPACLEAR.bit.GPIO23 = 1;

    GpioCtrlRegs.GPAAMSEL.bit.GPIO23 = 0;

    GpioCtrlRegs.GPBGMUX1.bit.GPIO34 = 0;
    GpioCtrlRegs.GPBMUX1.bit.GPIO34  = 0;
    GpioCtrlRegs.GPAGMUX2.bit.GPIO30 = 0;
    GpioCtrlRegs.GPAMUX2.bit.GPIO30  = 0;
    GpioCtrlRegs.GPBGMUX1.bit.GPIO39 = 0;
    GpioCtrlRegs.GPBMUX1.bit.GPIO39  = 0;
    GpioCtrlRegs.GPAGMUX2.bit.GPIO23 = 0;
    GpioCtrlRegs.GPAMUX2.bit.GPIO23  = 0;

    GpioCtrlRegs.GPBDIR.bit.GPIO34 = 1;
    GpioCtrlRegs.GPADIR.bit.GPIO30 = 1;
    GpioCtrlRegs.GPBDIR.bit.GPIO39 = 1;
    GpioCtrlRegs.GPADIR.bit.GPIO23 = 1;
    EDIS;
}

static Uint16 IsProtectedGpio(Uint16 pin)
{
    /* Protect 74HC595 control pins, JTAG (35/37), crystal (18), and out-of-range */
    if (pin > 59U) return 1U;
    if (pin == 30U || pin == 39U || pin == 23U || pin == 34U) return 1U;
    if (pin == 35U || pin == 37U || pin == 18U) return 1U;
    return 0U;
}

static Uint16 SetTestGpio(Uint16 pin, Uint16 state)
{
    Uint32 bitmask;
    Uint16 shift2;
    if (IsProtectedGpio(pin))
    {
        return 1U;
    }

    EALLOW;
    if (pin < 32U)
    {
        bitmask = 1UL << pin;
        if (pin == 22U)
        {
            GpioCtrlRegs.GPAAMSEL.bit.GPIO22 = 0;
        }
        if (pin < 16U)
        {
            shift2 = pin * 2U;
            GpioCtrlRegs.GPAGMUX1.all &= ~(3UL << shift2);
            GpioCtrlRegs.GPAMUX1.all  &= ~(3UL << shift2);
        }
        else
        {
            shift2 = (pin - 16U) * 2U;
            GpioCtrlRegs.GPAGMUX2.all &= ~(3UL << shift2);
            GpioCtrlRegs.GPAMUX2.all  &= ~(3UL << shift2);
        }

        if (state == 0U)
        {
            GpioCtrlRegs.GPADIR.all &= ~bitmask;
        }
        else
        {
            if (state == 2U) GpioDataRegs.GPASET.all = bitmask;
            else             GpioDataRegs.GPACLEAR.all = bitmask;
            GpioCtrlRegs.GPADIR.all |= bitmask;
        }
    }
    else
    {
        Uint16 bpin = pin - 32U;
        bitmask = 1UL << bpin;
        if (bpin < 16U)
        {
            shift2 = bpin * 2U;
            GpioCtrlRegs.GPBGMUX1.all &= ~(3UL << shift2);
            GpioCtrlRegs.GPBMUX1.all  &= ~(3UL << shift2);
        }
        else
        {
            shift2 = (bpin - 16U) * 2U;
            GpioCtrlRegs.GPBGMUX2.all &= ~(3UL << shift2);
            GpioCtrlRegs.GPBMUX2.all  &= ~(3UL << shift2);
        }

        if (state == 0U)
        {
            GpioCtrlRegs.GPBDIR.all &= ~bitmask;
        }
        else
        {
            if (state == 2U) GpioDataRegs.GPBSET.all = bitmask;
            else             GpioDataRegs.GPBCLEAR.all = bitmask;
            GpioCtrlRegs.GPBDIR.all |= bitmask;
        }
    }
    EDIS;
    return 0U;
}

void main(void)
{
    InitControlPinsSafe();
    InitSysCtrl();
    InitControlPinsSafe();
    ShiftOut24(TMUX_ALL_OFF_MASK);
    SetPin_OE(1);

    g_tmux.magic          = TMUX_MAGIC;
    g_tmux.req_mask24     = TMUX_ALL_OFF_MASK;
    g_tmux.applied_mask24 = TMUX_ALL_OFF_MASK;
    g_tmux.cmd_seq        = 0U;
    g_tmux.ack_seq        = 0U;
    g_tmux.cmd_mode       = 0U;
    g_tmux.req_oe         = 1U;
    g_tmux.applied_oe     = 1U;
    g_tmux.req_pin_bits   = 0x08U;
    g_tmux.heartbeat      = 0U;
    g_tmux.boot_count     = 1U;
    g_tmux.req_gpio       = 0U;
    g_tmux.req_gpio_state = 0U;
    g_tmux.test_status    = 0U;

    while (1)
    {
        if (g_tmux.cmd_seq != g_tmux.ack_seq)
        {
            Uint16 mode = g_tmux.cmd_mode;
            g_tmux.test_status = 0U;
            if (mode == 0U)
            {
                SetPin_OE(1);
                ShiftOut24(TMUX_ALL_OFF_MASK);
                g_tmux.applied_mask24 = TMUX_ALL_OFF_MASK;
                g_tmux.applied_oe     = 1U;
            }
            else if (mode == 1U)
            {
                Uint32 m = g_tmux.req_mask24 & 0x00FFFFFFUL;
                Uint16 oe = g_tmux.req_oe ? 1U : 0U;
                ShiftOut24(m);
                SetPin_OE(oe);
                g_tmux.applied_mask24 = m;
                g_tmux.applied_oe     = oe;
            }
            else if (mode == 2U)
            {
                Uint16 b = g_tmux.req_pin_bits;
                SetPin_DATA((b >> 0) & 1U);
                SetPin_CLK((b >> 1) & 1U);
                SetPin_LATCH((b >> 2) & 1U);
                SetPin_OE((b >> 3) & 1U);
                g_tmux.applied_oe = (b >> 3) & 1U;
            }
            else if (mode == 3U)
            {
                g_tmux.test_status = SetTestGpio(g_tmux.req_gpio, g_tmux.req_gpio_state);
            }
            g_tmux.ack_seq = g_tmux.cmd_seq;
        }
        DELAY_US(1000);
        g_tmux.heartbeat++;
    }
}
