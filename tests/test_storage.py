"""Tests for USB storage: app.routers.storage reads tsos-usb-data's state files, and
app.privileged.ops.format_usb only formats a /dev/sd* disk tsos-usb-data has seen."""

import asyncio
import json
import subprocess
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.privileged import ops
from app.routers import storage
from app.utils.privileged import PrivilegedCallError


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "USB_STATE_DIR", tmp_path)
    return tmp_path


def write(state_dir, name, **state):
    (state_dir / f"{name}.json").write_text(json.dumps({"name": name, **state}))


def test_lists_drives_sorted_and_skips_broken_files(state_dir):
    write(state_dir, "sdb1", disk="/dev/sdb", state="in_use")
    write(state_dir, "sda1", disk="/dev/sda", state="unsupported", fstype="vfat")
    (state_dir / "sdc1.json").write_text("{not json")
    (state_dir / "sdd1.tmp").write_text("{}")

    result = asyncio.run(storage.get_usb_storage())

    assert [d["name"] for d in result["drives"]] == ["sda1", "sdb1"]


def test_no_state_dir_means_no_drives(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "USB_STATE_DIR", tmp_path / "missing")
    assert asyncio.run(storage.get_usb_storage()) == {"drives": []}


def test_format_needs_the_disk_name_repeated(state_dir):
    write(state_dir, "sda1", disk="/dev/sda", state="unsupported")
    with pytest.raises(HTTPException) as e:
        asyncio.run(storage.format_usb("sda", storage.FormatRequest(confirm="sdb")))
    assert e.value.status_code == 400


def test_format_refuses_an_unknown_disk(state_dir):
    with pytest.raises(HTTPException) as e:
        asyncio.run(storage.format_usb("sda", storage.FormatRequest(confirm="sda")))
    assert e.value.status_code == 404


def test_format_runs_the_privileged_op(state_dir):
    write(state_dir, "sda1", disk="/dev/sda", state="unsupported")
    with patch.object(storage.privileged, "format_usb", AsyncMock(return_value={"formatted": True})) as op:
        assert asyncio.run(storage.format_usb("sda", storage.FormatRequest(confirm="sda"))) == {"formatted": True}
    op.assert_awaited_once_with("sda")


def test_format_reports_a_failed_privileged_op(state_dir):
    write(state_dir, "sda1", disk="/dev/sda", state="unsupported")
    failing = AsyncMock(side_effect=PrivilegedCallError("still mounted"))
    with patch.object(storage.privileged, "format_usb", failing), pytest.raises(HTTPException) as e:
        asyncio.run(storage.format_usb("sda", storage.FormatRequest(confirm="sda")))
    assert e.value.status_code == 500
    assert "still mounted" in e.value.detail


class TestFormatUsbOp:
    @pytest.mark.parametrize("disk", ["mmcblk0", "sda1", "../sda", "sda;reboot", "nvme0n1", ""])
    def test_rejects_anything_but_a_sd_disk_name(self, state_dir, disk):
        with pytest.raises(ops.PrivilegedOpError, match="not a USB disk name"):
            ops.format_usb(disk)

    def test_rejects_a_disk_tsos_usb_data_has_not_seen(self, state_dir):
        write(state_dir, "sdb1", disk="/dev/sdb", state="unsupported")
        with pytest.raises(ops.PrivilegedOpError, match="not a USB drive known"):
            ops.format_usb("sda")

    def test_runs_tsos_usb_data(self, state_dir):
        write(state_dir, "sda1", disk="/dev/sda", state="unsupported")
        done = subprocess.CompletedProcess([], 0, stdout="/dev/sda: formatted, /dev/sda1 is exFAT\n", stderr="")
        with patch.object(ops.subprocess, "run", return_value=done) as run:
            result = ops.format_usb("sda")
        assert run.call_args.args[0] == [ops.USB_DATA_SCRIPT, "format", "/dev/sda"]
        assert result == {"disk": "/dev/sda", "formatted": True, "output": ["/dev/sda: formatted, /dev/sda1 is exFAT"]}

    def test_reports_the_script_error(self, state_dir):
        write(state_dir, "sda1", disk="/dev/sda", state="unsupported")
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr="/dev/sda is still mounted at /mnt\n")
        with (
            patch.object(ops.subprocess, "run", return_value=failed),
            pytest.raises(ops.PrivilegedOpError, match="still mounted at /mnt"),
        ):
            ops.format_usb("sda")

    def test_cli_dispatches_format_usb(self, state_dir):
        from app.privileged import cli

        args = cli.build_parser().parse_args(["format-usb", "sda"])
        with patch.object(ops, "format_usb", return_value={"formatted": True}) as op:
            assert cli.dispatch_op(args) == {"formatted": True}
        op.assert_called_once_with("sda")
