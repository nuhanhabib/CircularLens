"""Misbehaving page readers for the parser sandbox tests (run in a child process)."""

import time


def hang(_data: bytes, _max_pages: int) -> list[str]:
    while True:
        time.sleep(1)


def allocate_without_limit(_data: bytes, _max_pages: int) -> list[str]:
    hoard = []
    while True:
        hoard.append(bytearray(50 * 1024 * 1024))
