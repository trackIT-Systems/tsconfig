// The web shell tells the backend PTY the size its terminal actually has.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { installBrowser } from './helpers.mjs';

test('fitTerminal sends the fitted terminal size, not a second proposal', async t => {
    const browser = installBrowser();
    t.after(browser.restore);
    const savedWebSocket = globalThis.WebSocket;
    globalThis.WebSocket = { OPEN: 1 };
    t.after(() => { globalThis.WebSocket = savedWebSocket; });

    const { shellViewer } = await import('../../app/static/js/components/shellViewer.js');
    const shell = shellViewer();
    const sent = [];
    // fit() settled on 186 columns; measured again afterwards, the addon proposes 187
    shell.terminal = { cols: 80, rows: 24 };
    shell.fitAddon = {
        fit() { shell.terminal.cols = 186; shell.terminal.rows = 88; },
        proposeDimensions() { return { cols: 187, rows: 88 }; },
    };
    shell.websocket = { readyState: 1, send: message => sent.push(JSON.parse(message)) };

    shell.fitTerminal();

    assert.deepEqual(sent, [{ type: 'resize', cols: 186, rows: 88 }]);
});
