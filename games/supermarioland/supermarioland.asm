; Empty MMC3 cartridge for checking the toolchain.
PPUCTRL          .EQU $2000
PPUMASK          .EQU $2001
MMC3_IRQ_DISABLE .EQU $E000
CPU_STACK_TOP    .EQU $FF
FIXED_BASE       .EQU $E000
VECTORS          .EQU $FFFA
PRG_BANK_BYTES   .EQU 8192
CHR_HALF_BYTES   .EQU 32768

.CODESEG
; XASM limits each reservation to 65535 bytes. Leave the last bank for Reset.
    .DSB (7*PRG_BANK_BYTES)
    .DSB (7*PRG_BANK_BYTES)
    .DSB (7*PRG_BANK_BYTES)
    .DSB (7*PRG_BANK_BYTES)
    .DSB (3*PRG_BANK_BYTES)
.ORG FIXED_BASE
Reset:
    SEI
    CLD
    LDX #CPU_STACK_TOP
    TXS
    INX
    STX MMC3_IRQ_DISABLE
    STX PPUMASK
    STX PPUCTRL
@@loopIdle:
    JMP @@loopIdle

Interrupt:
    RTI

CodeEnd:
    .DSB (VECTORS-CodeEnd)
    .DW Interrupt, Reset, Interrupt
    .DSB CHR_HALF_BYTES
    .DSB CHR_HALF_BYTES
