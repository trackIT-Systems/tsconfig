// The USB storage card of the status page: shows tsos-usb-data's drive states,
// warns about drives not used for /data, and formats one only after a confirmation.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { diskName, formatFstype, formatSize, usbStorage } from '../../app/static/js/components/usbStorage.js';
import { installBrowser } from './helpers.mjs';

const tick = () => new Promise(resolve => setImmediate(resolve));

const FAT32 = {
    device: '/dev/sda1', name: 'sda1', disk: '/dev/sda', vendor: 'SanDisk', model: 'Ultra', size: 32e9,
    fstype: 'vfat', label: 'STICK', mountpoint: null, data: false, fsck: null, state: 'unsupported',
    message: 'FAT32 holds at most 65,534 entries per directory',
};
const EXFAT = {
    device: '/dev/sdb1', name: 'sdb1', disk: '/dev/sdb', vendor: null, model: null, size: 64e9,
    fstype: 'exfat', label: 'DATA', mountpoint: '/media/DATA', data: true,
    fsck: { returncode: 1, repaired: true, output: [] }, state: 'in_use', message: 'In use as /data',
};

test('helpers', () => {
    assert.equal(formatSize(32e9), '32.0 GB');
    assert.equal(formatSize(512e6), '512.0 MB');
    assert.equal(formatSize(0), '–');
    assert.equal(formatFstype('vfat'), 'FAT32');
    assert.equal(formatFstype(null), 'no file system');
    assert.equal(formatFstype('btrfs'), 'btrfs');
    assert.equal(diskName(FAT32), 'sda');
});

test('loads the drives with the status page; only unused drives are problems', async t => {
    const browser = installBrowser();
    t.after(browser.restore);
    browser.respond({ match: /api\/storage\/usb$/, method: 'GET', body: { drives: [FAT32, EXFAT] } });
    const card = usbStorage();
    card.init();
    await tick();
    assert.deepEqual(card.drives.map(d => d.device), ['/dev/sda1', '/dev/sdb1']);
    assert.deepEqual(card.problems.map(d => d.device), ['/dev/sda1']);
    // the /data drive gets a line only because its check repaired errors
    assert.deepEqual(card.notices.map(d => d.device), ['/dev/sda1', '/dev/sdb1']);
    assert.match(card.notice(FAT32), /^is not used, recordings go to the internal storage\. FAT32/);
    assert.match(card.notice(EXFAT), /repaired errors/);
    assert.deepEqual(card.notices.filter(d => !d.fsck?.repaired && d.state === 'in_use'), []);
    assert.equal(card.stateInfo(EXFAT).text, 'In use as /data');
    assert.equal(card.describe(FAT32), '/dev/sda1 · "STICK" · SanDisk Ultra');
    card.destroy();
});

test('formats only after the confirmation, repeating the disk name', async t => {
    const browser = installBrowser();
    t.after(browser.restore);
    browser.respond({ match: /api\/storage\/usb$/, method: 'GET', body: { drives: [FAT32] } });
    browser.respond({ match: /api\/storage\/usb\/sda\/format$/, method: 'POST', body: { formatted: true } });
    const card = usbStorage();
    card.init();
    await tick();
    const asked = [];

    browser.window.confirm = message => { asked.push(message); return false; };
    await card.formatDrive(FAT32);
    assert.equal(browser.calls.filter(c => c.method === 'POST').length, 0);
    assert.match(asked[0], /Everything on the drive will be erased/);

    browser.window.confirm = () => true;
    await card.formatDrive(FAT32);
    assert.deepEqual(browser.calls.filter(c => c.method === 'POST').map(c => [c.url, c.body]), [
        ['/api/storage/usb/sda/format', { confirm: 'sda' }],
    ]);
    assert.equal(card.formatError, null);
    card.destroy();
});

test('shows why formatting failed', async t => {
    const browser = installBrowser();
    t.after(browser.restore);
    browser.respond({ match: /api\/storage\/usb\/sda\/format$/, method: 'POST', status: 500, body: { detail: '/dev/sda is still mounted at /mnt' } });
    browser.window.confirm = () => true;
    const card = usbStorage();
    card.init();
    await card.formatDrive(FAT32);
    assert.equal(card.formatError, '/dev/sda is still mounted at /mnt');
    card.destroy();
});
