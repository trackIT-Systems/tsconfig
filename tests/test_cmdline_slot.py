"""cmdline.txt path on flat and slotted boot partitions (tsOS-base#68)."""

from app.configs.cmdline import active_cmdline_path


def test_flat_boot_partition(tmp_path):
    (tmp_path / "config.txt").write_text("arm_64bit=1\nauto_initramfs=1\n")
    assert active_cmdline_path(tmp_path) == tmp_path / "cmdline.txt"


def test_missing_config(tmp_path):
    assert active_cmdline_path(tmp_path) == tmp_path / "cmdline.txt"


def test_slotted_boot_partition(tmp_path):
    (tmp_path / "config.txt").write_text(
        "[all]\narm_64bit=1\nos_prefix=slot-clonefs/\ninclude slot-clonefs/config.txt\n"
    )
    (tmp_path / "slot-clonefs").mkdir()
    (tmp_path / "slot-clonefs" / "cmdline.txt").write_text("root=/dev/mmcblk0p3\n")
    assert active_cmdline_path(tmp_path) == tmp_path / "slot-clonefs" / "cmdline.txt"


def test_slot_without_cmdline_falls_back(tmp_path):
    (tmp_path / "config.txt").write_text("os_prefix=slot-rootfs/\n")
    assert active_cmdline_path(tmp_path) == tmp_path / "cmdline.txt"
