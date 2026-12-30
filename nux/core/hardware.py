"""Quanta memoria ha il PC, e se un modello ci sta."""
import ctypes
import sys

GB = 10**9
MARGIN = GB  # memoria usata da Windows e dai calcoli
# Classe delle schede video nel registro di Windows
DISPLAY = (r"SYSTEM\CurrentControlSet\Control\Class"
           r"\{4d36e968-e325-11ce-bfc1-08002be10318}")


def gpu_memory():
    """Byte della scheda video più capiente, 0 se non si riesce a leggerli."""
    if sys.platform != "win32":
        return 0
    import winreg
    sizes = [0]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DISPLAY) as cards:
        for i in range(winreg.QueryInfoKey(cards)[0]):
            try:
                with winreg.OpenKey(cards, winreg.EnumKey(cards, i)) as card:
                    size = winreg.QueryValueEx(
                        card, "HardwareInformation.qwMemorySize")[0]
            except OSError:  # chiave protetta o scheda senza questo dato
                continue
            sizes.append(int.from_bytes(size, "little")
                         if isinstance(size, bytes) else size)
    return max(sizes)


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (name, ctypes.c_uint64) for name in (
            "total", "available", "total_page", "available_page",
            "total_virtual", "available_virtual", "extended")]


def ram():
    if sys.platform != "win32":
        return 0
    status = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.total


def estimate(size, context=1.5 * GB):
    """Memoria per usare un modello che pesa size byte, con contesto a 16k.

    Il contesto cresce con il modello: circa 2 GB per un 8B, 6 GB per un 70B.
    """
    return int(size + context + size / 10 + MARGIN)


def fit(size, gpu, memory):
    """gpu: ci sta tutto. slow: serve anche la RAM. big: non ci sta."""
    if not gpu:
        return "unknown"
    need = estimate(size)
    if need <= gpu:
        return "gpu"
    # metà della RAM resta a Windows e agli altri programmi
    return "slow" if need <= gpu + memory / 2 else "big"
