; Public build stub. This is not a game implementation and cannot pass
; behavioral acceptance. Copy into your private implementation directory to begin.
PPUCTRL .EQU $2000
PPUMASK .EQU $2001
CPU_STACK_TOP .EQU $FF
NROM_PRG_BASE .EQU $8000
CPU_VECTOR_BASE .EQU $FFFA
NROM_CHR_BYTES .EQU 8192

.CODESEG
.ORG NROM_PRG_BASE
Reset:
    SEI
    CLD
    LDX #CPU_STACK_TOP
    TXS
    INX
    STX PPUCTRL
    STX PPUMASK
@@loopIdle:
    JMP @@loopIdle
NMI:
    RTI
IRQ:
    RTI
StubPayloadEnd:
    .DSB (CPU_VECTOR_BASE-StubPayloadEnd)
    .DW NMI, Reset, IRQ
    .DSB NROM_CHR_BYTES
