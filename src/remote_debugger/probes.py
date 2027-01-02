"""The Probe Types and Target Profiles supported by OpenOCD 0.12.0 and later."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProbeType:
    id: str
    label: str
    interface: str
    transport: str  # Tcl that selects SWD.


@dataclass(frozen=True)
class TargetProfile:
    id: str
    label: str

    @property
    def script(self) -> str:
        return f"target/{self.id}.cfg"


PROBE_TYPES = {probe.id: probe for probe in (
    # OpenOCD 0.12.0 drives an ST-Link as "hla_swd". Raspberry Pi OS ships a later
    # snapshot, which only knows "swd".
    ProbeType("st-link", "ST-Link", "interface/stlink.cfg",
              "if {[catch {transport select hla_swd}]} {transport select swd}"),
    ProbeType("cmsis-dap", "CMSIS-DAP", "interface/cmsis-dap.cfg", "transport select swd"),
)}

TARGET_PROFILES = {id: TargetProfile(id, label) for id, label in (
    ("stm32f0x", "STM32F0"), ("stm32f1x", "STM32F1"), ("stm32f2x", "STM32F2"),
    ("stm32f3x", "STM32F3"), ("stm32f4x", "STM32F4"), ("stm32f7x", "STM32F7"),
    ("stm32g0x", "STM32G0"), ("stm32g4x", "STM32G4"), ("stm32h7x", "STM32H7"),
    ("stm32l0", "STM32L0"), ("stm32l1", "STM32L1"), ("stm32l4x", "STM32L4"),
    ("stm32l5x", "STM32L5"), ("stm32u5x", "STM32U5"), ("stm32wbx", "STM32WB"),
    ("stm32wlx", "STM32WL"),
)}
