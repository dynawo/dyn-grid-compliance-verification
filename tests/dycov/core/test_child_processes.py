#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
import os
import subprocess
import time

from dycov.core.child_processes import ProcessRegistry, stop_processes


def _start(command: str) -> subprocess.Popen:
    return subprocess.Popen(["bash", "-c", command], preexec_fn=os.setsid)


def test_the_registry_lists_the_processes_still_running():
    registry = ProcessRegistry()
    running = _start("sleep 30")
    ended = _start("true")
    ended.wait()
    registry.add(running)
    registry.add(ended)
    try:
        assert registry.active() == [running]
        registry.discard(running)
        registry.discard(running)
        assert registry.active() == []
    finally:
        stop_processes([running], timeout=1.0)


def test_a_process_group_that_ends_when_asked_is_stopped():
    proc = _start("sleep 30")

    stop_processes([proc], timeout=5.0)

    assert proc.wait(timeout=5.0) is not None


def test_a_process_group_that_ignores_the_request_is_killed():
    proc = _start("trap '' TERM; while true; do sleep 0.1; done")
    time.sleep(0.2)

    stop_processes([proc], timeout=0.3)

    assert proc.wait(timeout=5.0) is not None


def test_stopping_a_process_that_has_already_ended_does_not_raise():
    proc = _start("true")
    proc.wait()

    stop_processes([proc], timeout=0.1)
