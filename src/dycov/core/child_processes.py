#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The child processes the tool starts in a process group of their own, Dynawo and pdflatex, and
how they are stopped when a run ends early."""

from __future__ import annotations

import os
import signal
import subprocess
import time


class ProcessRegistry:
    """The child processes a part of the tool has started and not yet seen end."""

    def __init__(self) -> None:
        self._procs: list[subprocess.Popen] = []

    def add(self, p: subprocess.Popen) -> None:
        self._procs.append(p)

    def discard(self, p: subprocess.Popen) -> None:
        try:
            self._procs.remove(p)
        except ValueError:
            pass

    def active(self) -> list[subprocess.Popen]:
        return [p for p in list(self._procs) if p and p.poll() is None]


def kill_process(proc: subprocess.Popen) -> None:
    """Kill a process and all its children.

    Parameters
    ----------
    proc : subprocess.Popen
        The process to kill.
    """
    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)


def stop_processes(procs: list[subprocess.Popen], timeout: float) -> None:
    """Ask the process group of each process to end, wait for them up to a deadline, and kill
    those still running. Best-effort: never raises.

    Parameters
    ----------
    procs : list[subprocess.Popen]
        The processes to stop.
    timeout : float
        Time in seconds to wait for processes to terminate after sending SIGTERM before sending
        SIGKILL.
    """
    _sigterm_all(procs)
    _wait_with_deadline(procs, timeout)
    _sigkill_survivors(procs)


def _sigterm_all(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except Exception:
            try:
                p.terminate()
            except Exception:
                pass


def _wait_with_deadline(procs: list[subprocess.Popen], timeout: float) -> None:
    deadline = time.time() + max(0.0, timeout)
    for p in procs:
        rem = deadline - time.time()
        if rem <= 0:
            break
        try:
            p.wait(timeout=rem)
        except Exception:
            pass


def _sigkill_survivors(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is not None:
            continue
        try:
            kill_process(p)
        except Exception:
            pass
