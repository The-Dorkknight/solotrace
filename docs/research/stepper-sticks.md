# Stepper driver sticks (A4988, DRV8825, TMC2208/2209, SPI types)

Added in 0.10.2-wip. Parts: `MOD_STEPPER_A4988`, `MOD_STEPPER_DRV8825`, `MOD_STEPPER_TMC2209`, `MOD_STEPPER_SPI`.

## Geometry (verified from a text source)

KiCad `Pololu_Breakout-16_15.2x20.3mm`: 16 pads, 2.54 mm pitch, rows 12.7 mm apart (0.5 inch), board 15.2 x 20.3 mm
(0.6 x 0.8 inch). Numbered like a DIP: 1 to 8 down the left row, 9 to 16 up the right row, so pin 9 is across from pin 8.
(Plain DIP-16 spacing would be 15.24 mm: these boards are narrower, so a wide DIP part is NOT a substitute.)

## Pin order

| Part | Left row, pins 1 to 8 | Right row, pins 9 to 16 | Source / status |
|---|---|---|---|
| A4988 | ENABLE MS1 MS2 MS3 RESET SLEEP STEP DIR | VMOT GND 2B 2A 1A 1B VDD GND | Left row and the names: Wokwi `wokwi-a4988` pin table (which does not give the rows). Right-row order: widely published, not confirmed from a text source in this session. |
| DRV8825 | ENABLE M0 M1 M2 RESET SLEEP STEP DIR | VMOT GND B2 B1 A1 A2 FAULT GND | **Not checked** against a text source (Pololu's page gives the pictures only). Compare with the print. |
| TMC2209 / TMC2208 | EN MS1 MS2 PDN PDN2 CLK STEP DIR | VM GND A2 A1 B1 B2 VIO GND | BigTreeTech TMC2209 page (J1 / J2). The TMC2208 names were not checked. |
| SPI type (TMC2130, 2160, 5160...) | EN P2 P3 P4 P5 P6 STEP DIR | VM GND P11 P12 P13 P14 VIO GND | Names in between **unknown**: Watterott and FYSETC list the functions but the physical order is only in pictures. |

Common to all four: EN first and STEP, DIR last on the left; VM(OT) and GND first and VIO/VDD and GND last on the right (from the sources above).

## Not done

No heatsink or pot keep-outs, no module-specific sizes for other sticks (e.g. 5160 big heatsink boards), no mounting holes. Nothing has been plugged into a real driver module.
