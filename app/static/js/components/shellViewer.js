import { apiUrl } from '../utils/apiUtils.js';

export function shellViewer() {
    return {
        isConnected: false,
        isConnecting: false,
        connectionError: null,
        terminal: null,
        websocket: null,
        sessionId: null,
        fitAddon: null,
        resizeObserver: null,
        resizeHandler: null,
        hasFocused: false,
        modalShowHandler: null,
        modalHideHandler: null,
        clickHandler: null,
        initialized: false,

        init() {
            // Only initialize once to prevent duplicate event listeners
            if (this.initialized) {
                return;
            }
            this.initialized = true;
            
            // Generate a unique session ID
            this.sessionId = 'shell_' + Math.random().toString(36).substr(2, 9);
            
            const modal = document.getElementById('shellModal');
            
            // Store handlers so they can be removed if needed
            this.modalShowHandler = () => {
                // Generate a new session ID each time the modal is opened
                this.sessionId = 'shell_' + Math.random().toString(36).substr(2, 9);
                
                // Reset connection state
                this.isConnected = false;
                this.isConnecting = false;
                this.connectionError = null;
                this.hasFocused = false;
                
                this.$nextTick(() => {
                    this.initTerminal();
                    setTimeout(() => {
                        this.connect();
                    }, 200); // Give terminal more time to initialize
                });
            };

            this.modalHideHandler = () => {
                this.disconnect();
                this.destroyTerminal();
                
                // Reset all state
                this.isConnected = false;
                this.isConnecting = false;
                this.connectionError = null;
                this.websocket = null;
            };
            
            // Add event listeners
            modal.addEventListener('shown.bs.modal', this.modalShowHandler);
            modal.addEventListener('hidden.bs.modal', this.modalHideHandler);
        },

        initTerminal() {
            if (this.terminal) {
                this.destroyTerminal();
            }

            // Ensure terminal container is ready
            const terminalContainer = document.getElementById('terminal');
            if (!terminalContainer) {
                return;
            }

            // Create xterm.js terminal instance
            this.terminal = new Terminal({
                cursorBlink: true,
                fontSize: 14,
                fontFamily: 'Consolas, "Liberation Mono", Menlo, Courier, monospace',
                theme: {
                    background: '#000000',
                    foreground: '#ffffff',
                    cursor: '#ffffff',
                    selection: '#ffffff40'
                },
                convertEol: true,
                disableStdin: false,
                allowProposedApi: true
            });

            // Create and load the fit addon
            this.fitAddon = new FitAddon.FitAddon();
            this.terminal.loadAddon(this.fitAddon);

            // Open terminal in the container
            this.terminal.open(terminalContainer);

            // Show the terminal container
            terminalContainer.style.display = 'block';

            // Handle terminal input
            this.terminal.onData((data) => {
                if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
                    this.websocket.send(JSON.stringify({
                        type: 'input',
                        data: data
                    }));
                }
            });

            // Initial fit after a small delay to ensure container is properly sized
            this.$nextTick(() => {
                setTimeout(() => {
                    this.fitTerminal();
                }, 100);
            });
            
            // Add click handler to focus terminal when clicked (fallback)
            // Store handler reference for cleanup
            this.clickHandler = () => {
                this.focusTerminal();
            };
            terminalContainer.addEventListener('click', this.clickHandler);

            // Handle window resize
            this.resizeHandler = () => {
                this.fitTerminal();
            };
            window.addEventListener('resize', this.resizeHandler);

            // Handle modal resize events
            const modal = document.getElementById('shellModal');
            this.resizeObserver = new ResizeObserver(() => {
                this.fitTerminal();
            });
            this.resizeObserver.observe(modal);
        },

        focusTerminal() {
            if (this.terminal) {
                try {
                    // Try multiple methods to ensure focus works
                    this.terminal.focus();
                    
                    // Also try focusing the textarea element directly (xterm.js uses this for input)
                    // The textarea is in the terminal's element tree
                    const terminalElement = this.terminal.element;
                    if (terminalElement) {
                        // Try to find the textarea element used by xterm.js
                        const textarea = terminalElement.querySelector('.xterm-helper-textarea');
                        if (textarea) {
                            // Use setTimeout to ensure DOM is ready
                            setTimeout(() => {
                                textarea.focus();
                                // Also try click to ensure focus is captured
                                textarea.click();
                            }, 0);
                        }
                        
                        // Also try focusing the terminal element itself
                        terminalElement.focus();
                    }
                } catch (error) {
                    console.warn('Error focusing terminal:', error);
                }
            }
        },

        fitTerminal() {
            if (this.terminal && this.fitAddon) {
                try {
                    // Use the fit addon for proper terminal sizing
                    this.fitAddon.fit();

                    // Tell the backend PTY the size the terminal has now. Not a
                    // second proposeDimensions(): measured again right after
                    // fit(), it can come out a column wider than what fit() set,
                    // and full-screen programs then wrap every line.
                    if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
                        this.websocket.send(JSON.stringify({
                            type: 'resize',
                            cols: this.terminal.cols,
                            rows: this.terminal.rows
                        }));
                    }
                } catch (error) {
                    console.warn('Error fitting terminal:', error);
                    // Fallback to manual calculation
                    this.manualFitTerminal();
                }
            }
        },

        manualFitTerminal() {
            if (this.terminal) {
                const container = document.getElementById('terminal');
                if (container) {
                    const rect = container.getBoundingClientRect();
                    
                    // Create a temporary element to measure character dimensions
                    const measureElement = document.createElement('div');
                    measureElement.style.fontFamily = this.terminal.options.fontFamily;
                    measureElement.style.fontSize = this.terminal.options.fontSize + 'px';
                    measureElement.style.position = 'absolute';
                    measureElement.style.visibility = 'hidden';
                    measureElement.style.whiteSpace = 'pre';
                    measureElement.textContent = 'W'.repeat(10); // Use 'W' as it's typically the widest character
                    
                    document.body.appendChild(measureElement);
                    
                    const charWidth = measureElement.offsetWidth / 10;
                    const charHeight = measureElement.offsetHeight;
                    
                    document.body.removeChild(measureElement);
                    
                    // Calculate dimensions with some padding
                    const padding = 16; // Account for container padding
                    const cols = Math.floor((rect.width - padding) / charWidth);
                    const rows = Math.floor((rect.height - padding) / charHeight);
                    
                    if (cols > 0 && rows > 0) {
                        this.terminal.resize(cols, rows);
                        
                        // Send resize information to the backend
                        if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
                            this.websocket.send(JSON.stringify({
                                type: 'resize',
                                cols: cols,
                                rows: rows
                            }));
                        }
                    }
                }
            }
        },

        connect() {
            if (this.isConnecting || this.isConnected) {
                return;
            }

            this.isConnecting = true;
            this.connectionError = null;

            // Create WebSocket connection
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const baseUrl = window.BASE_URL || '';
            const wsUrl = `${protocol}//${window.location.host}${baseUrl}/api/shell/ws/${this.sessionId}`;
            
            this.websocket = new WebSocket(wsUrl);

            this.websocket.onopen = () => {
                this.isConnecting = false;
                this.isConnected = true;
                this.connectionError = null;
                
                if (this.terminal) {
                    this.terminal.clear();
                    this.terminal.write('\x1b[32mTerminal connected successfully!\x1b[0m\r\n');
                    this.terminal.write('\x1b[90mUsing your default shell...\x1b[0m\r\n');
                    
                    // Ensure terminal is properly sized after connection
                    setTimeout(() => {
                        this.fitTerminal();
                    }, 100);
                }
            };

            this.websocket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    
                    if (data.type === 'output' && this.terminal) {
                        this.terminal.write(data.data);
                        // Focus terminal when we receive first output (shell is ready)
                        if (!this.hasFocused && this.isConnected) {
                            // Wait a bit for the output to be written, then focus
                            setTimeout(() => {
                                this.focusTerminal();
                                this.hasFocused = true;
                            }, 100);
                        }
                    } else if (data.type === 'error') {
                        if (this.terminal) {
                            this.terminal.write(`\x1b[31mError: ${data.data}\x1b[0m\r\n`);
                        }
                        this.connectionError = data.data;
                    } else if (data.type === 'exit') {
                        if (this.terminal) {
                            this.terminal.write(`\x1b[33m\r\n${data.data}\x1b[0m\r\n`);
                            // If exit code is 0 (normal exit), automatically close the modal
                            if (data.exit_code === 0) {
                                this.terminal.write('\x1b[90mShell exited normally. Closing...\x1b[0m\r\n');
                                // Close modal after a short delay to show the message
                                setTimeout(() => {
                                    const modalElement = document.getElementById('shellModal');
                                    if (modalElement) {
                                        // Try to get existing modal instance
                                        let modal = bootstrap.Modal.getInstance(modalElement);
                                        // If no instance exists, create one
                                        if (!modal) {
                                            modal = new bootstrap.Modal(modalElement);
                                        }
                                        if (modal) {
                                            modal.hide();
                                        }
                                    }
                                }, 500);
                            } else {
                                this.terminal.write('\x1b[90mConnection will close automatically...\x1b[0m\r\n');
                            }
                        }
                        // Mark as disconnected
                        this.isConnected = false;
                        this.isConnecting = false;
                    }
                } catch (e) {
                    console.error('Error parsing WebSocket message:', e);
                }
            };

            this.websocket.onerror = (error) => {
                this.connectionError = 'WebSocket connection failed';
                this.isConnecting = false;
                this.isConnected = false;
                
                if (this.terminal) {
                    this.terminal.write('\x1b[31mConnection failed. Try closing and reopening the modal.\x1b[0m\r\n');
                }
            };

            this.websocket.onclose = (event) => {
                this.isConnecting = false;
                this.isConnected = false;
                
                if (this.terminal && !this.connectionError) {
                    this.terminal.write('\x1b[33m\r\nConnection closed\x1b[0m\r\n');
                }
            };
        },

        disconnect() {
            if (this.websocket) {
                this.websocket.close();
                this.websocket = null;
            }
            this.isConnected = false;
            this.isConnecting = false;
            this.connectionError = null;
        },

        reconnect() {
            this.disconnect();
            
            // Generate a new session ID for reconnection
            this.sessionId = 'shell_' + Math.random().toString(36).substr(2, 9);
            
            this.$nextTick(() => {
                // Ensure terminal is properly fitted before connecting
                if (this.terminal) {
                    setTimeout(() => {
                        this.fitTerminal();
                        // Wait a bit more to ensure terminal is fully ready
                        setTimeout(() => {
                            this.connect();
                        }, 100);
                    }, 100);
                } else {
                    this.connect();
                }
            });
        },

        clearTerminal() {
            if (this.terminal) {
                this.terminal.clear();
            }
        },

        destroyTerminal() {
            // Clean up resize observers and handlers
            if (this.resizeObserver) {
                this.resizeObserver.disconnect();
                this.resizeObserver = null;
            }
            
            if (this.resizeHandler) {
                window.removeEventListener('resize', this.resizeHandler);
                this.resizeHandler = null;
            }
            
            // Remove click handler to prevent accumulation
            const terminalContainer = document.getElementById('terminal');
            if (terminalContainer && this.clickHandler) {
                terminalContainer.removeEventListener('click', this.clickHandler);
                this.clickHandler = null;
            }
            
            // Clean up terminal and addon carefully
            if (this.terminal) {
                try {
                    // Only dispose if the terminal is still valid and not already disposed
                    if (this.terminal.element && this.terminal.element.parentNode) {
                        this.terminal.dispose();
                    }
                } catch (error) {
                    // Silently handle disposal errors - they're usually harmless
                }
                this.terminal = null;
            }
            
            // Clear addon reference
            this.fitAddon = null;
            
            const terminalElement = document.getElementById('terminal');
            if (terminalElement) {
                terminalElement.style.display = 'none';
                terminalElement.innerHTML = '';
            }
        }
    };
}

