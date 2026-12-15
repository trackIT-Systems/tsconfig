"""USB storage for /data: the state of every drive, and formatting a drive as exFAT.

tsOS-base's tsos-usb-data (run by devmon for every removable drive) checks, mounts and binds
exFAT and ext4 drives on /data and leaves other file systems alone, FAT32 above all. It writes one
JSON file per partition to /run/tsos-usb-data/, which this router only reads. Formatting runs
tsos-usb-data as root through tsconfig-privileged (`format-usb`). See tsOS-base's
docs/architecture.md, "USB storage".
"""

import json
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.logging_config import get_logger
from app.privileged import ops
from app.utils import privileged
from app.utils.privileged import PrivilegedCallError

logger = get_logger(__name__)

router = APIRouter(prefix="/api/storage", tags=["storage"])


class FormatRequest(BaseModel):
    """Formatting erases the drive: the caller repeats the disk name to confirm."""

    confirm: str = Field(..., description="The disk name again, e.g. 'sda'")


def read_states() -> list[dict[str, Any]]:
    """The drives' state files, sorted by device; unreadable ones are skipped."""
    states = []
    for path in sorted(ops.USB_STATE_DIR.glob("*.json")):
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError) as e:
            logger.debug("Skipping %s: %s", path, e)
            continue
        if isinstance(state, dict):
            states.append(state)
    return states


@router.get("/usb")
async def get_usb_storage() -> dict[str, Any]:
    """Every USB drive partition devmon reported, with its state for /data.

    `state` is one of `in_use` (bound on /data), `mounted` (another drive is /data), `checking`,
    `unsupported` (not mounted, e.g. FAT32), `repair_failed` or `mount_failed`; `message` says why.
    """
    return {"drives": read_states()}


@router.post("/usb/{disk}/format")
async def format_usb(disk: str, request: FormatRequest) -> dict[str, Any]:
    """Erase the USB drive `disk` (e.g. "sda") and create one exFAT partition.

    The drive is unmounted first; afterwards devmon picks up the new partition, and it becomes
    /data unless another drive is.
    """
    if request.confirm != disk:
        raise HTTPException(status_code=400, detail="confirm must repeat the disk name")
    if f"/dev/{disk}" not in ops.usb_disks():
        raise HTTPException(status_code=404, detail=f"no USB drive /dev/{disk}")
    try:
        result = await privileged.format_usb(disk)
    except PrivilegedCallError as e:
        logger.warning("Formatting /dev/%s failed: %s", disk, e)
        raise HTTPException(status_code=500, detail=str(e)) from e
    logger.info("Formatted /dev/%s as exFAT", disk)
    return result
