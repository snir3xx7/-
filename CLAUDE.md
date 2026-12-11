# Notes for Claude

- Monid CLI in cloud sessions: run it as `NODE_USE_ENV_PROXY=1 monid ...` (Node's fetch otherwise ignores the HTTPS proxy and fails with ENOTFOUND). The real API key is injected by the proxy; the locally stored key is a placeholder.
- Monid runs cost money: ask the user before any paid `monid run`.
