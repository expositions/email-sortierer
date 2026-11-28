"""Ressourcen-Wächter: hält mindestens 10 % RAM, CPU und GPU-Zeit frei.

- RAM: „verfügbar“ = freie + inaktive + spekulative + löschbare Seiten (vm_stat).
  Vor dem Laden eines Modells muss nach Abzug des Modellbedarfs noch die Reserve
  übrig sein. Vor jeder Mail muss die Reserve frei sein, sonst wird gewartet.
- CPU: 1-Minuten-Last muss unter 90 % der Kernzahl liegen, sonst wird gewartet.
  Ollama bekommt höchstens 90 % der Kerne als Threads.
- GPU: nach jeder Anfrage wird eine Pause von 1/9 der Rechenzeit eingelegt,
  so bleibt die GPU mindestens 10 % der Zeit unbelastet.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

RESERVE = 0.10
GIB = 2**30


def nur_macos(was: str) -> None:
    """Bricht mit einer verständlichen Meldung ab, wenn nicht macOS läuft."""
    if sys.platform != "darwin":
        raise SystemExit(f"{was} geht nur unter macOS (Schlüsselbund, vm_stat, launchd).")


def ram_gesamt() -> int:
    return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)


def ram_verfuegbar() -> int:
    t = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    seite = int(re.search(r"page size of (\d+)", t).group(1))
    summe = 0
    for k in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"):
        m = re.search(k + r":\s+(\d+)", t)
        summe += int(m.group(1)) if m else 0
    return summe * seite


def cpu_kerne() -> int:
    return os.cpu_count() or 1


def cpu_last() -> float:
    return os.getloadavg()[0]


def threads_fuer_ollama() -> int:
    return max(1, int(cpu_kerne() * (1 - RESERVE)))


def platte_frei_anteil(pfad: str = os.path.expanduser("~")) -> float:
    u = shutil.disk_usage(pfad)
    return u.free / u.total


class Waechter:
    def __init__(self, reserve: float = RESERVE, max_warten_s: float = 600, ausgabe=print):
        self.reserve = reserve
        self.max_warten_s = max_warten_s
        self.ausgabe = ausgabe
        nur_macos("Der Ressourcen-Wächter")
        self.gesamt = ram_gesamt()
        self.min_frei = int(self.gesamt * reserve)
        self.messungen: list[tuple[float, float]] = []  # (RAM frei Anteil, CPU-Last Anteil)

    def zustand(self) -> tuple[float, float]:
        ram = ram_verfuegbar() / self.gesamt
        cpu = cpu_last() / cpu_kerne()
        self.messungen.append((ram, cpu))
        return ram, cpu

    def darf_modell_laden(self, modell_bytes: int) -> tuple[bool, str]:
        frei = ram_verfuegbar()
        rest = frei - modell_bytes
        text = (f"RAM frei {frei / GIB:.1f} GB, Modell braucht ca. {modell_bytes / GIB:.1f} GB, "
                f"Rest {rest / GIB:.1f} GB, Reserve {self.min_frei / GIB:.1f} GB")
        return rest >= self.min_frei, text

    def warte_auf_luft(self) -> None:
        """Blockiert, bis RAM- und CPU-Reserve frei sind. Bricht nach max_warten_s ab."""
        start = time.monotonic()
        gemeldet = False
        while True:
            ram, cpu = self.zustand()
            if ram >= self.reserve and cpu <= 1 - self.reserve:
                return
            if not gemeldet:
                self.ausgabe(f"  [Wächter] Pause: RAM frei {ram:.0%}, CPU-Last {cpu:.0%} – warte …")
                gemeldet = True
            if time.monotonic() - start > self.max_warten_s:
                raise SystemExit("Abbruch: Der Rechner ist seit 10 Minuten ausgelastet. Später erneut starten.")
            time.sleep(5)

    def pause_nach(self, rechenzeit_s: float) -> None:
        time.sleep(rechenzeit_s * self.reserve / (1 - self.reserve))

    def bericht(self) -> str:
        if not self.messungen:
            return "keine Messungen"
        ram_min = min(m[0] for m in self.messungen)
        cpu_max = max(m[1] for m in self.messungen)
        return f"niedrigster freier RAM {ram_min:.0%}, höchste CPU-Last {cpu_max:.0%} ({len(self.messungen)} Messungen)"
