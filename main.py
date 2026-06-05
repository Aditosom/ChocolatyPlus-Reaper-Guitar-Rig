"""FastAPI app: startup, routes, static serving (spec §4.1, §4.6).

Run with:
    uvicorn main:app --host 0.0.0.0 --port 8765 --reload
"""

import asyncio
import json
import os

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
import midi_io
import osc_out
import patch
import presets
import state
import ws

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

app = FastAPI(title="Neural Rig — demo")

_pitch_count = 0   # inbound pitch messages from the tuner agent (diagnostics)


@app.on_event("startup")
async def _startup():
    # Capture the running loop so the MIDI thread can broadcast through it.
    ws.set_loop(asyncio.get_running_loop())

    state.load()
    osc_out.init()
    midi_io.init()
    patch.startup()
    # Start listening to the foot controller; patch.footswitch dispatches by mode.
    midi_io.set_footswitch_callback(patch.footswitch)
    midi_io.set_expression_callback(patch.expression)
    midi_io.start_listener()
    print(f"[main] rig up. http://localhost:{config.HTTP_PORT}/  "
          f"(config at /config)")


@app.on_event("shutdown")
async def _shutdown():
    midi_io.close()


# --- Pages -----------------------------------------------------------------

@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/config")
async def config_page():
    return FileResponse(os.path.join(STATIC_DIR, "config.html"))


@app.get("/tuner-agent")
async def tuner_agent_page():
    """The pitch-detection agent — open this on the PC (localhost) so it can
    capture the guitar input and feed note/cents to the tuner overlay."""
    return FileResponse(os.path.join(STATIC_DIR, "tuner-agent.html"))


# --- API -------------------------------------------------------------------

@app.get("/api/state")
async def api_state():
    return JSONResponse(state.state_dict())


@app.get("/api/rig")
async def api_get_rig():
    return JSONResponse(state.get_rig())


@app.get("/api/presets/{plugin}")
async def api_presets(plugin: str):
    """Scan the plugin's Neural DSP preset folder for the builder UI."""
    if plugin not in config.NEURAL_PRESET_DIRS:
        return JSONResponse({"error": f"unknown plugin '{plugin}'"}, status_code=404)
    return JSONResponse({"plugin": plugin, "presets": presets.scan_presets(plugin)})


@app.put("/api/rig")
async def api_put_rig(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be valid JSON"}, status_code=400)
    try:
        new_state = state.replace_rig(body)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    ws.broadcast_state()
    return JSONResponse(new_state)


@app.post("/api/setup/{setup_id}/activate")
async def api_activate_setup(setup_id: str):
    try:
        patch.activate_setup(setup_id)
    except KeyError:
        return JSONResponse({"error": f"unknown setup '{setup_id}'"}, status_code=404)
    return JSONResponse(state.state_dict())


@app.post("/api/patch/{index}/activate")
async def api_activate_patch(index: int):
    if not (0 <= index <= 3):
        return JSONResponse({"error": "patch index must be 0-3"}, status_code=400)
    patch.patch_change(index)
    return JSONResponse(state.state_dict())


@app.post("/api/tuner/toggle")
async def api_tuner_toggle():
    """Toggle the tuner from the UI (same as S1 long-press)."""
    patch.toggle_tuner()
    return JSONResponse(state.state_dict())


@app.post("/api/stomp/toggle")
async def api_stomp_toggle():
    """Toggle Stomp Mode from the UI (same as S2 long-press)."""
    patch.toggle_stomp()
    return JSONResponse(state.state_dict())


@app.post("/api/expr/toggle")
async def api_expr_toggle():
    """Turn the expression effect ON/OFF (same as S4 long-press). Board-wide; does
    NOT change wah/whacky."""
    patch.toggle_expr_on()
    return JSONResponse(state.state_dict())


@app.post("/api/expr/type/{t}")
async def api_expr_type(t: str):
    """Switch the expression effect type to wah / whacky (from the header). Persists
    onto the active patch."""
    if t not in ("wah", "whacky"):
        return JSONResponse({"error": "type must be wah/whacky"}, status_code=400)
    patch.set_expr_type(t)
    return JSONResponse(state.state_dict())


@app.post("/api/click/toggle")
async def api_click_toggle():
    """Enable/disable the click track (mutes/unmutes its REAPER track)."""
    patch.toggle_click()
    return JSONResponse(state.state_dict())


@app.post("/api/click/tap")
async def api_click_tap():
    """Tap-tempo from the touchscreen — sets project BPM from tap intervals."""
    patch.click_tap()
    return JSONResponse(state.state_dict())


@app.post("/api/click/bpm")
async def api_click_bpm(request: Request):
    """Set the project tempo directly. Body: {"bpm": int}."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be valid JSON"}, status_code=400)
    patch.set_bpm(body.get("bpm"))
    return JSONResponse(state.state_dict())


@app.post("/api/loop/toggle")
async def api_loop_toggle():
    """Enter/exit Loop Mode (same as S3 long-press)."""
    patch.toggle_loop()
    return JSONResponse(state.state_dict())


@app.post("/api/loop/action/{name}")
async def api_loop_action(name: str):
    """Drive the looper from the tablet: rec / play / reverse / clear (same as the
    foot taps in Loop Mode)."""
    fns = {"rec": patch._loop_rec, "play": patch._loop_play,
           "reverse": patch._loop_reverse, "clear": patch.loop_clear}
    fn = fns.get(name)
    if fn is None:
        return JSONResponse({"error": f"unknown loop action '{name}'"}, status_code=400)
    fn()
    return JSONResponse(state.state_dict())


@app.post("/api/loop/sync")
async def api_loop_sync(request: Request):
    """Set looper sync mode. Body: {"mode": "free" | "sync"}."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be valid JSON"}, status_code=400)
    patch.set_loop_sync(body.get("mode"))
    return JSONResponse(state.state_dict())


@app.post("/api/setup/{setup_id}/reorder")
async def api_reorder_patch(setup_id: str, request: Request):
    """Move a patch within a setup (drag-to-reorder from the performance view).
    Body: {"from": int, "to": int}."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be valid JSON"}, status_code=400)
    try:
        state.reorder_patch(setup_id, body.get("from"), body.get("to"))
    except KeyError:
        return JSONResponse({"error": f"unknown setup '{setup_id}'"}, status_code=404)
    except (IndexError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    ws.broadcast_state()
    return JSONResponse(state.state_dict())


# --- WebSocket -------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws.connect(websocket)
    try:
        while True:
            text = await websocket.receive_text()
            # The tuner agent pushes pitch updates: {"type":"pitch", note, cents, freq}.
            # Everything else stays render-from-server.
            try:
                data = json.loads(text)
            except (ValueError, TypeError):
                continue
            if data.get("type") == "pitch":
                state.set_tuner_pitch(data.get("note"), data.get("cents"), data.get("freq"))
                global _pitch_count
                _pitch_count += 1
                if _pitch_count % 20 == 1:
                    print(f"[tuner] pitch from agent: {data.get('note')} "
                          f"{data.get('cents')}c (#{_pitch_count}, active={state.tuner_active()})")
                if state.tuner_active():
                    ws.broadcast_state()
    except WebSocketDisconnect:
        ws.disconnect(websocket)
    except Exception:
        ws.disconnect(websocket)


# Static files (css/js). Mounted last so it doesn't shadow API routes.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
