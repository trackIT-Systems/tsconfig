import { serverModeManager } from '../managers/serverModeManager.js';
import { compose } from '../mixins/compose.js';
import { lifecycleMixin } from '../mixins/lifecycleMixin.js';

/** How each state of tsos-usb-data is shown: badge text and colour, and whether it is a problem. */
export const USB_STATES = {
    in_use: { text: 'In use as /data', badge: 'text-bg-success', problem: false },
    mounted: { text: 'Mounted', badge: 'text-bg-secondary', problem: false },
    checking: { text: 'Checking', badge: 'text-bg-info', problem: false },
    unsupported: { text: 'Not used', badge: 'text-bg-warning', problem: true },
    repair_failed: { text: 'Repair failed', badge: 'text-bg-danger', problem: true },
    mount_failed: { text: 'Mount failed', badge: 'text-bg-danger', problem: true },
};

const FSTYPE_NAMES = { vfat: 'FAT32', exfat: 'exFAT', ext4: 'ext4', ntfs: 'NTFS' };

/** Bytes as GB/MB with one decimal, as drive makers count (powers of 1000). */
export function formatSize(bytes) {
    if (!bytes) return '–';
    if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
    return `${(bytes / 1e6).toFixed(1)} MB`;
}

/** The drive's file system for display; "no file system" when blkid found none. */
export function formatFstype(fstype) {
    if (!fstype) return 'no file system';
    return FSTYPE_NAMES[fstype] ?? fstype;
}

/** The whole disk of a partition state, e.g. "sda" for {disk: "/dev/sda"}. */
export function diskName(drive) {
    return (drive?.disk ?? '').replace(/^\/dev\//, '');
}

/**
 * USB drives under the disk usage of the status page. tsOS-base's tsos-usb-data decides
 * which drives become /data (exFAT and ext4, after a file system check) and
 * leaves the others alone (FAT32 above all); this card shows each drive's
 * state from /api/storage/usb in one line per drive that isn't plain /data,
 * and offers to format an unused one as exFAT. Reloads with the status page and every few
 * seconds while a drive is being checked or formatted.
 */
export function usbStorage() {
    return compose(lifecycleMixin(), {
        drives: [],
        // disk name being formatted, and the last error
        formatting: null,
        formatError: null,
        pollTimer: null,

        init() {
            this.listen(window, 'status-refreshed', () => this.loadDrives());
            this.onDestroy(() => clearTimeout(this.pollTimer));
            this.loadDrives();
        },

        /** Load again in a few seconds, unless the card is gone. */
        pollSoon() {
            clearTimeout(this.pollTimer);
            if (!this.destroyed) this.pollTimer = setTimeout(() => this.loadDrives(), 3000);
        },

        async loadDrives() {
            try {
                const response = await fetch(serverModeManager.buildApiUrl('/api/storage/usb'));
                this.drives = response.ok ? (await response.json()).drives ?? [] : [];
            } catch (err) {
                console.error('Failed to load USB storage:', err);
                this.drives = [];
            }
            // follow a check, or a format until devmon has picked the drive up again
            if (this.formatting || this.drives.some(d => d.state === 'checking')) this.pollSoon();
        },

        stateInfo(drive) {
            return USB_STATES[drive.state] ?? { text: drive.state, badge: 'text-bg-secondary', problem: true };
        },

        get problems() {
            return this.drives.filter(d => this.stateInfo(d).problem);
        },

        /** Drives worth a line under the disk usage: all but a /data drive whose check found nothing. */
        get notices() {
            return this.drives.filter(d => d.state !== 'in_use' || d.fsck?.repaired);
        },

        /** The line's text: why a drive isn't used, or what happened to it. */
        notice(drive) {
            if (drive.state === 'in_use') return 'is /data; the file system check repaired errors (removed without unmounting?).';
            if (this.stateInfo(drive).problem) return `is not used, recordings go to the internal storage. ${drive.message ?? ''}`.trim();
            return drive.message ?? this.stateInfo(drive).text;
        },

        describe(drive) {
            const name = [drive.vendor, drive.model].filter(Boolean).join(' ');
            const label = drive.label ? `"${drive.label}"` : '';
            return [drive.device, label, name].filter(Boolean).join(' · ');
        },

        formatSize,
        formatFstype,

        async formatDrive(drive) {
            const disk = diskName(drive);
            if (!disk || this.formatting) return;
            const what = `${drive.disk} (${this.describe(drive)}, ${formatSize(drive.size)}, ${formatFstype(drive.fstype)})`;
            if (!window.confirm(`Format ${what} as exFAT?\n\nEverything on the drive will be erased.`)) return;
            this.formatting = disk;
            this.formatError = null;
            try {
                const response = await fetch(serverModeManager.buildApiUrl(`/api/storage/usb/${disk}/format`), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ confirm: disk }),
                });
                if (!response.ok) {
                    const body = await response.json().catch(() => ({}));
                    this.formatError = body.detail || `Formatting failed (${response.status})`;
                }
            } catch (err) {
                this.formatError = err.message;
            } finally {
                this.formatting = null;
            }
            // devmon needs a moment to report the new partition
            await this.loadDrives();
            this.pollSoon();
        },
    });
}
