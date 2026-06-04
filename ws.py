"""WebSocket connection manager (spec §4.8).

Clients are dumb mirrors: they connect, receive the full state immediately and
on every change, and never send messages back (they drive changes via HTTP).

Thread bridge: patch changes can originate on the MIDI listener thread (not the
asyncio loop). broadcast_state() is safe to call from any thread — it hops onto
the captured event loop with run_coroutine_threadsafe.
"""

import asyncio
import json

import state

_connections = set()
_loop = None   # the FastAPI/uvicorn event loop, captured at startup


def set_loop(loop):
    global _loop
    _loop = loop


async def connect(websocket):
    await websocket.accept()
    _connections.add(websocket)
    # Send current state immediately on connect.
    try:
        await websocket.send_text(json.dumps(state.state_dict()))
    except Exception:
        _connections.discard(websocket)


def disconnect(websocket):
    _connections.discard(websocket)


async def _broadcast(payload):
    dead = []
    for conn in list(_connections):
        try:
            await conn.send_text(payload)
        except Exception:
            dead.append(conn)
    for conn in dead:
        _connections.discard(conn)


def broadcast_state():
    """Serialize current state and push to all clients. Thread-safe: schedules
    the async send on the captured event loop."""
    payload = json.dumps(state.state_dict())
    if _loop is None:
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None

    if running is _loop:
        # Already on the loop (called from an async route) — fire and forget.
        asyncio.create_task(_broadcast(payload))
    else:
        # Called from another thread (MIDI listener) — hop onto the loop.
        asyncio.run_coroutine_threadsafe(_broadcast(payload), _loop)
