# Viewport-Only Streaming Setup

## Overview

This guide explains how to stream **only the 3D viewport** (no editor panels, menus, or toolbars) from a Kit application to a web browser using WebRTC. The standard `my_company.my_editor_streaming.kit` streams the entire Omniverse editor UI. The custom `my_company.my_viewer_streaming.kit` described here strips all of that away and streams a clean render view.

The key insight: `omni.kit.livestream.app` captures the **entire application framebuffer** — there is no setting to stream "just the viewport." To achieve viewport-only streaming, the Kit application itself must render nothing but the viewport in its window.

## Prerequisites

- **kit-app-template** repository cloned and buildable
- **web-viewer-sample** repository cloned with `npm install` completed ([GitHub](https://github.com/NVIDIA-Omniverse/web-viewer-sample))
- NVIDIA RTX GPU with up-to-date drivers
- Node.js installed (for the web viewer)

## Architecture

```
┌──────────────────────────┐       WebRTC        ┌─────────────────────┐
│  Kit App (headless)      │ ──────────────────►  │  Browser            │
│  my_company.my_viewer_   │  signal: 49100       │  localhost:5173     │
│  streaming.kit           │  stream: 47998       │  (web-viewer-sample)│
│                          │                      │                     │
│  ┌────────────────────┐  │                      │  Pure viewport      │
│  │ Viewport (locked)  │  │                      │  render only        │
│  │ fills full window  │  │                      │                     │
│  └────────────────────┘  │                      └─────────────────────┘
└──────────────────────────┘
```

## Project Structure (relevant files only)

```
kit-app-template/
├── premake5.lua                          # Build config — each app needs define_app() here
├── repo.toml                             # Repo config — apps listed in [repo_precache_exts]
├── repo.bat / repo.sh                    # Build/launch entry points
├── test-scenes/
│   └── warehouse.usda                    # Sample scene (Isaac Warehouse) for streaming tests
├── source/
│   ├── apps/
│   │   ├── my_company.my_editor.kit              # Full editor (Stage, Property, Console, etc.)
│   │   ├── my_company.my_editor_streaming.kit     # Streams the full editor UI
│   │   ├── my_company.my_viewer_streaming.kit     # *** Viewport-only streaming (this guide) ***
│   │   └── usc_composer.kit
│   └── extensions/
│       ├── my_company.viewport_lock/              # Custom ext: keeps viewport alive + auto-loads scene
│       │   ├── config/extension.toml
│       │   ├── premake5.lua
│       │   └── my_company/viewport_lock/
│       │       ├── __init__.py
│       │       └── extension.py
│       ├── my_company.waypoint_nav/               # Custom ext: waypoint camera switching via WebRTC messages
│       │   ├── config/extension.toml
│       │   ├── premake5.lua
│       │   └── my_company/waypoint_nav/
│       │       ├── __init__.py
│       │       └── extension.py
│       ├── my_company.click_travel/               # Custom ext: click-to-travel via ray-ground intersection
│       │   ├── config/extension.toml
│       │   ├── premake5.lua
│       │   └── my_company/click_travel/
│       │       ├── __init__.py
│       │       └── extension.py
│       └── ...other extensions...
└── _build/windows-x86_64/release/        # Build output (generated)
    ├── kit/                               # Kit SDK runtime
    ├── exts/                              # Local extensions linked from source/extensions/
    ├── extscache/                         # Downloaded registry extensions
    ├── apps/                              # App .kit files copied here
    └── my_company.my_viewer_streaming.kit.bat   # Generated launcher script
```

## Quick Start

### 1. Build

```powershell
.\repo.bat build
```

### 2. Launch the Kit app headless

```powershell
.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window
```

Wait for the console to print **`app ready`** — this means the RTX renderer has initialized and the WebRTC stream is active. First launch may take 20–30s for shader compilation; subsequent launches are faster.

### 3. Start the web viewer (separate terminal)

```powershell
cd path\to\web-viewer-sample
npm run dev
```

### 4. Connect in browser

Open `http://localhost:5173` in a Chromium-based browser. Select the streaming option and connect. You should see a clean 3D viewport with no editor UI.

## How the Build System Connects Everything

A new `.kit` app requires registration in **three places**:

### 1. The `.kit` file itself

Located in `source/apps/`. This is the application definition — it lists dependencies, settings, and extension versions.

### 2. `premake5.lua` (root)

Each app must be registered with `define_app()`:

```lua
define_app("my_company.my_editor.kit")
define_app("my_company.my_editor_streaming.kit")
define_app("my_company.my_viewer_streaming.kit")    -- added
define_app("usc_composer.kit")
```

This generates the launcher `.bat` script in the build output (`_build/.../release/<app>.kit.bat`).

### 3. `repo.toml` — `[repo_precache_exts]` section

The app must be listed so extensions are pre-cached during build:

```toml
[repo_precache_exts]
apps = [
    "${root}/source/apps/my_company.my_editor.kit",
    "${root}/source/apps/my_company.my_editor_streaming.kit",
    "${root}/source/apps/my_company.my_viewer_streaming.kit",    # added
    "${root}/source/apps/usc_composer.kit",
]
```

### Extension registration

Local extensions in `source/extensions/` are auto-discovered by the build system **if they have a `premake5.lua`** in their root folder. This file tells premake how to link the extension into `_build/.../release/exts/`. Without it, the extension exists in source but the built app cannot find it.

Minimal `premake5.lua` for a Python-only extension:

```lua
local ext = get_current_extension_info()
project_ext(ext)
repo_build.prebuild_link {
    { "my_company", ext.target_dir.."/my_company" },
}
```

## How the Viewer Kit Works (Design Decisions)

### Why not just layer on top of `my_company.my_editor`?

The standard streaming pattern (`my_company.my_editor_streaming.kit`) depends on the full editor:

```toml
[dependencies]
"my_company.my_editor" = {}
"omni.kit.livestream.app" = {}
```

This pulls in every editor panel extension (Stage, Property, Console, Content Browser, menus, toolbars). Since `omni.kit.livestream.app` streams the full framebuffer, all of that UI appears in the browser. There is no setting in the livestream extension to crop or filter the stream.

### What the viewer kit does instead

`my_company.my_viewer_streaming.kit` declares its own minimal dependency set — no editor base app:

| Extension | Why |
|-----------|-----|
| `omni.kit.uiapp` | Minimal UI host. Pulls in `omni.kit.mainwindow` (dock space) + `omni.kit.renderer.core` + `omni.uiaudio`. Does NOT pull in any editor panels. |
| `omni.kit.viewport.window` | The actual 3D viewport |
| `omni.hydra.rtx` | RTX renderer |
| `omni.kit.livestream.app` | WebRTC full-framebuffer streaming |
| `omni.kit.manipulator.camera` | Camera navigation (orbit, pan, zoom) |
| `omni.kit.manipulator.selection` | Click-to-select prims |
| `my_company.viewport_lock` | Prevents viewport tab from being closed (see below) |
| `my_company.waypoint_nav` | Scans `/Waypoints` cameras, sends list to browser, handles teleport requests |
| `my_company.click_travel` | Click-to-travel: ray casts from click to ground plane, animates camera |

### Settings that make it viewport-only

```toml
# The viewport fills the entire Kit window (no padding, no dock gutters)
[settings.app.viewport.defaults]
fillViewport = true

[settings.persistent.app]
viewport.noPadding = true

# Menu bar and status bar are hidden
[settings.exts."omni.kit.mainwindow"]
showMenuBar = false
showStatusBar = false

# All viewport overlays are hidden
[settings.app.viewport.defaults]
guide.grid.visible = false
guide.axis.visible = false
hud.visible = false
scene.cameras.visible = false
scene.lights.visible = false

# User config from previous sessions cannot re-enable panels
[settings.app.settings]
persistent = false
loadUserConfig = false

# Editor panel extensions are explicitly blocked from loading
[settings.app.extensions]
exclude = [
    "omni.kit.developer.bundle",
    "omni.kit.widget.cache_indicator",
    "omni.kit.window.console",
    "omni.kit.window.content_browser",
    "omni.kit.window.property",
    "omni.kit.window.stage",
    "omni.kit.window.status_bar",
    "omni.kit.menu.file",
    "omni.kit.menu.edit",
    "omni.kit.menu.create",
    "omni.kit.menu.common",
]
```

### Viewport Lock extension

`my_company.viewport_lock` is a lightweight Python extension that prevents the viewport from being accidentally closed inside a streaming session. It also handles auto-loading a USD scene on startup.

**What it does:**
1. On startup, finds the `omni.ui.Window` titled `"Viewport"` and applies `WINDOW_FLAGS_NO_CLOSE` (removes the X button from the tab)
2. Runs a watchdog coroutine every 2 seconds — if the viewport window is missing (e.g., closed via keyboard shortcut), it re-creates and re-locks it
3. Reads the `/app/auto_load_usd` carb setting — if set, opens that USD stage asynchronously after the first frame (see "Loading a USD Scene on Startup" below)

**Extension structure:**
```
my_company.viewport_lock/
├── config/extension.toml    # Declares dependency on omni.kit.viewport.window
├── premake5.lua             # Links into build
└── my_company/viewport_lock/
    ├── __init__.py           # Re-exports extension.py
    └── extension.py          # ViewportLockExtension class
```

The extension is loaded last via `{ order = 1000 }` in the kit file dependencies to ensure the viewport window exists before it tries to lock it.

### WebRTC ports

| Port | Protocol | Purpose |
|------|----------|---------|
| 49100 | TCP | WebRTC signaling |
| 47998 | UDP | Media stream |

Configured in the `.kit` file under `[settings.exts."omni.kit.livestream.app".primaryStream]`. Change these if you have port conflicts or need to run multiple streaming instances.

## Loading a USD Scene on Startup

By default the viewer streaming app starts with an empty stage (black screen). To stream an actual scene, the app needs to open a USD file programmatically on startup.

### How it works

The `my_company.viewport_lock` extension (which already runs at startup) reads the carb setting `/app/auto_load_usd`. If set, it opens that stage asynchronously after the first frame update.

The relevant code in `extension.py`:

```python
def _try_auto_load_stage(self):
    settings = carb.settings.get_settings()
    stage_path = settings.get("/app/auto_load_usd")
    if stage_path:
        async def _open():
            await omni.kit.app.get_app().next_update_async()
            omni.usd.get_context().open_stage(stage_path)
        asyncio.ensure_future(_open())
```

### Setting the scene path in the kit file

In `my_company.my_viewer_streaming.kit`, set these two values under `[settings.app]`:

```toml
[settings.app]
content.emptyStageOnStart = false
auto_load_usd = "C:/path/to/your/scene.usda"
```

**Important:** Use an **absolute path** with forward slashes. The `${app}` variable resolves to the build output directory (`_build/windows-x86_64/release/apps`), not the repo root, so relative paths using `${app}` are unreliable for files outside the build tree.

### Overriding the scene at launch time (without editing the kit file)

You can override any carb setting from the command line with `--/<setting>=<value>`:

```powershell
.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window --/app/auto_load_usd="C:/scenes/other_scene.usd"
```

### What does NOT work

Passing a USD file as a positional CLI argument does **not** open it:

```powershell
# This does NOT load the scene — Kit ignores the positional arg
.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window "C:/scenes/scene.usd"
```

Kit apps do not accept a positional file path. You must use the `/app/auto_load_usd` setting or open the stage from extension code.

## Scene Building Workflow

### Understanding the architecture

The Kit streaming app **is** the Omniverse runtime — it bundles the USD stage, RTX renderer, viewport, and WebRTC streaming in a single process. You do not run a separate Omniverse instance that the streamer "connects to." The pipeline is:

```
Kit app loads USD → RTX renders it → WebRTC streams frames → Browser displays video
```

The web viewer in the browser is a thin client that receives video frames. It does not know or care what scene is loaded.

### Building scenes with the Composer

The `usc_composer.kit` app is a full Omniverse editor with Stage panel, Property panel, Content Browser, Create menu, and more:

```powershell
.\repo.bat launch usc_composer.kit
```

Use this to visually build your scene, then **File > Save As** to a `.usd` / `.usda` file. Update the `auto_load_usd` path in the viewer streaming kit file to point at the saved scene.

### Workflows for editing + streaming

| Workflow | How | Live updates? | Browser shows |
|----------|-----|---------------|---------------|
| **Build then stream** | Edit in Composer, save, close, launch viewer streaming | No — restart needed after each save | Clean viewport only |
| **Editor streaming** | Launch `my_company.my_editor_streaming.kit` with a window | Yes — instant | Full editor UI (panels, menus) |
| **Nucleus live sync** | Both Composer and viewer streaming open the same `omniverse://` stage | Yes — real-time | Clean viewport only |

For development, **build-then-stream** is the simplest. For production multi-user collaboration, Nucleus is the proper solution.

## Performance Optimization for Streaming

The default scene render settings (especially path tracing) can make viewport navigation extremely laggy over WebRTC. The following optimizations were applied to `my_company.my_viewer_streaming.kit` and made a dramatic difference.

### 1. Force RTX Real-Time mode (biggest impact)

Many USD scenes (including NVIDIA sample scenes) default to `RealTimePathTracing`, which traces full light paths per pixel. This is beautiful but far too slow for interactive streaming. Switching to `RaytracedLighting` (rasterization with ray-traced shadows and reflections) is 5–10x faster:

```toml
[settings]
rtx.rendermode = "RaytracedLighting"
rtx.directLighting.sampledLighting.enabled = false
```

This overrides whatever render mode the USD scene requests. The scene file's `omni:rtx:rendermode` attribute is ignored in favor of the kit file setting.

### 2. Lower the stream resolution

Fewer pixels = less render time + less video encoding overhead + less bandwidth. 1280x720 is sharp enough for a browser window and roughly 2.25x cheaper to render than 1920x1080:

```toml
[settings.app]
renderer.resolution.width = 1280
renderer.resolution.height = 720
window.width = 1280
window.height = 720
```

### 3. Reduce reflection bounces

Default reflection bounces (4+) are expensive. One bounce is usually sufficient for streaming:

```toml
[settings]
rtx.reflections.maxReflectionBounces = 1
rtx.indirectDiffuse.enabled = true
```

### 4. Enable DLSS

DLSS upscales from a lower internal resolution using AI, giving near-free performance:

```toml
[settings]
rtx.post.dlss.execMode = 1
rtx-transient.post.dlss.internalUpscaleMode = 77000
```

### If still laggy

Further options if performance is still insufficient:

- Drop resolution to 960x540
- Disable reflections entirely: `rtx.reflections.enabled = false`
- Lower stream FPS: `targetFps = 24` in the WebRTC section
- Disable indirect diffuse: `rtx.indirectDiffuse.enabled = false`

## Scene Traversal System

The viewer streaming app supports two interactive navigation features that work over WebRTC:

1. **Waypoint teleport** — click a button in the browser to instantly switch to a predefined camera viewpoint
2. **Click-to-travel** — click on the floor in travel mode to smoothly animate the camera to that spot

Both features use a **messaging bridge** between the browser (React) and the Kit app (Python). The browser sends JSON messages via WebRTC; Kit extensions receive them as carb events, manipulate the USD stage, and the updated viewport is streamed back.

### Architecture

```
Browser (React)                          Kit App (Python extensions)
─────────────────                        ──────────────────────────
WaypointPanel.tsx                        my_company.waypoint_nav
  click button                             ← teleportToWaypoint message
  → sends teleportToWaypoint               sets vp_api.camera_path to waypoint camera
  ← receives waypointsList                 → sends waypointsList on connect

TravelOverlay.tsx                        my_company.click_travel
  left-click on floor                      ← travelClick message (ndc_x, ndc_y)
  → sends travelClick                      ray casts to ground plane
  ← receives travelResult                  switches to /TravelCamera, animates translate
                                           → sends travelResult
  right-drag to look around
  → sends lookDrag (dx, dy)                ← lookDrag message
    throttled at 50ms                      rotates active camera's xformOp:rotateXYZ

StreamOnlyWindow.tsx
  routes all messages through AppStream.sendMessage()
  receives custom events via handleCustomEvent callback
```

### WebRTC messaging protocol

All messages are JSON strings sent via `AppStream.sendMessage()` in the browser and received as carb events in Kit. The format is:

```json
{ "event_type": "<name>", "payload": { ... } }
```

**Browser → Kit messages:**

| Event | Payload | Handler |
|-------|---------|---------|
| `requestWaypoints` | `{}` | `waypoint_nav._on_request_waypoints` |
| `teleportToWaypoint` | `{ "camera_path": "/Waypoints/Lobby" }` | `waypoint_nav._on_teleport_request` |
| `enableTravelMode` | `{}` | `click_travel._on_enable` |
| `disableTravelMode` | `{}` | `click_travel._on_disable` |
| `travelClick` | `{ "ndc_x": 0.5, "ndc_y": 0.7 }` | `click_travel._on_travel_click` |
| `lookDrag` | `{ "dx": 12.5, "dy": -3.0 }` | `click_travel._on_look_drag` |

**Kit → Browser messages:**

| Event | Payload | Handled in |
|-------|---------|------------|
| `waypointsList` | `{ "waypoints": [{ "name": "Lobby", "path": "/Waypoints/Lobby" }, ...] }` | `StreamOnlyWindow._handleCustomEvent` |
| `travelResult` | `{ "success": true, "message": "Traveling" }` | `StreamOnlyWindow._handleCustomEvent` |
| `travelModeState` | `{ "enabled": true }` | `StreamOnlyWindow._handleCustomEvent` |

### How Kit extensions register for messages

Both extensions follow the same pattern for WebRTC message registration:

```python
from carb.eventdispatcher import get_eventdispatcher
import omni.kit.livestream.messaging as messaging

# 1. Register outgoing event types so the messaging bridge knows to forward them
messaging.register_event_type_to_send("waypointsList")
omni.kit.app.register_event_alias(
    carb.events.type_from_string("waypointsList"), "waypointsList"
)

# 2. Register incoming event observers
ed = get_eventdispatcher()
ed.observe_event(
    observer_name="WaypointNav:requestWaypoints",
    event_name="requestWaypoints",
    on_event=self._on_request_waypoints,
)

# 3. Dispatch outgoing events (received by browser as custom events)
get_eventdispatcher().dispatch_event(
    "waypointsList",
    payload={"waypoints": self._waypoints},
)
```

Both `register_event_alias` (maps carb event ID to string name) and `register_event_type_to_send` (tells the livestream bridge to forward dispatched events to the browser) are required for bidirectional messaging.

## Waypoint Navigation

The `my_company.waypoint_nav` extension scans the USD stage for Camera prims under a `/Waypoints` scope. It sends the list to the browser, which renders a floating panel. Clicking a waypoint button tells Kit to switch the active viewport camera to that waypoint's Camera prim.

### How waypoint teleport works

The key design decision: **waypoints switch the viewport camera path** rather than copying transforms.

Kit's `omni.kit.manipulator.camera` continuously overwrites `xformOp:translate` and `xformOp:rotateXYZ` on the active camera each frame. Writing those ops directly from extension code gets stomped immediately. Instead, `waypoint_nav` sets `vp_api.camera_path` to point at the waypoint's Camera prim, which the manipulator respects because it now renders from a completely different prim:

```python
def _teleport_to(self, camera_path: str):
    vp_api = get_active_viewport()
    vp_api.camera_path = camera_path  # e.g. "/Waypoints/Lobby"
```

This means each waypoint camera prim in the USD scene is a real camera that the viewport renders through directly — not just a data container for position/rotation.

### Adding waypoints to a scene

Create a `Scope` named `Waypoints` at the root of your scene, then add `Camera` prims inside it:

```usda
def Scope "Waypoints"
{
    def Camera "Lobby"
    {
        float focalLength = 24
        float horizontalAperture = 20.955
        float verticalAperture = 15.2908
        float2 clippingRange = (1, 10000000)
        float3 xformOp:rotateXYZ = (-5, 180, 0)
        double3 xformOp:translate = (200, 250, -800)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }

    def Camera "Loading_Dock"
    {
        float focalLength = 18
        float horizontalAperture = 20.955
        float verticalAperture = 15.2908
        float2 clippingRange = (1, 10000000)
        float3 xformOp:rotateXYZ = (0, 90, 0)
        double3 xformOp:translate = (120, 200, -180)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }
}
```

**Key fields to customize:**

| Field | What it controls | Example |
|-------|-----------------|---------|
| Camera prim name | Button label (underscores become spaces) | `"Loading_Dock"` → "Loading Dock" |
| `xformOp:translate` | Camera position `(X, Y, Z)` in scene units | `(200, 250, -800)` |
| `xformOp:rotateXYZ` | Camera orientation `(pitch, yaw, roll)` in degrees | `(-5, 180, 0)` = slightly down, facing back |
| `focalLength` | Field of view (smaller = wider) | `15` = ultrawide, `24` = normal, `50` = telephoto |

### Adding waypoints visually in the Composer (recommended)

Easier than guessing coordinates:

1. Launch the Composer: `.\repo.bat launch usc_composer.kit`
2. Open your scene
3. Navigate the viewport to the position you want as a waypoint
4. **Create > Camera** to place a camera at the current view
5. In the Stage panel, create a Scope at root level named `Waypoints` if one doesn't exist (**Create > Scope**)
6. Drag the camera under `/Waypoints` in the Stage panel
7. Rename it descriptively (e.g., `Lobby`, `Loading_Dock`, `Roof_View`)
8. Repeat for each waypoint, then save the scene

### Extension structure

```
my_company.waypoint_nav/
├── config/extension.toml     # Declares deps on omni.kit.viewport.window, omni.usd
├── premake5.lua              # Links into build
└── my_company/waypoint_nav/
    ├── __init__.py
    └── extension.py          # WaypointNavExtension class
```

Registered in the viewer streaming kit file with `{ order = 900 }` so it loads before `viewport_lock` (order 1000) but after the viewport window is created.

## Click-to-Travel

The `my_company.click_travel` extension lets the user click on the floor in the browser to walk there. The browser captures the click's normalized screen position and sends it to Kit, which casts a ray from the camera through that point, intersects it with a ground plane, and smoothly animates the camera to the hit location.

### How click-to-travel works

Like waypoints, click-to-travel uses the **camera-path-switching pattern** to avoid the manipulator conflict. On startup, the extension creates a `/TravelCamera` prim in the USD stage. When the user clicks:

1. User clicks "Travel Mode" button in browser → sends `enableTravelMode` to Kit
2. `TravelOverlay` renders over the stream, capturing mouse events
3. User left-clicks on the floor → overlay computes NDC coordinates (0-1 range) and sends `travelClick`
4. Kit's `_on_travel_click` handler:
   - Reads the active camera's aperture, focal length, and world transform
   - Builds a world-space ray from the NDC point
   - Intersects the ray with the ground plane at `GROUND_Y` (default 0.0)
   - If the ray hits the ground and points downward:
     - Copies the current camera's position and rotation onto `/TravelCamera`
     - Switches `vp_api.camera_path` to `/TravelCamera`
     - Smoothly animates `/TravelCamera`'s `xformOp:translate` from the current position to the target over `TRAVEL_DURATION` seconds using smoothstep easing
5. Kit dispatches `travelResult` back to the browser (success/failure)

Because the extension owns `/TravelCamera` and switches to it before animating, the camera manipulator doesn't fight the animation — the same principle that makes waypoints work.

### Right-click look-around in travel mode

The overlay also supports **right-click drag to look around** without leaving travel mode:

1. User right-clicks and drags on the overlay
2. The overlay accumulates mouse `dx`/`dy` deltas and sends throttled `lookDrag` messages to Kit (every 50ms, ~20fps)
3. Kit's `_on_look_drag` handler rotates the active camera's `xformOp:rotateXYZ` (pitch and yaw) by the delta scaled by `LOOK_SENSITIVITY`
4. The directional arrow cursor hides during right-drag and reappears on release

This works because `lookDrag` messages are lightweight (one JSON message every 50ms) and the rotation writes to whichever camera is currently active (`/TravelCamera` or a waypoint camera).

### Configurable constants

These are at the top of `click_travel/extension.py` and should be adjusted per scene:

| Constant | Default | What it controls |
|----------|---------|-----------------|
| `GROUND_Y` | `0.0` | Y-coordinate of the walkable ground plane |
| `EYE_HEIGHT` | `200.0` | Camera height above ground (in scene units — 200 = 2m at `metersPerUnit=0.01`) |
| `TRAVEL_DURATION` | `0.55` | Animation duration in seconds |
| `MAX_TRAVEL_DISTANCE` | `50000.0` | Maximum ray-ground intersection distance (rejects clicks that are too far) |
| `COI_DISTANCE` | `1000.0` | Center-of-interest distance set after animation (affects orbit behavior) |
| `LOOK_SENSITIVITY` | `0.25` | Degrees of rotation per pixel of mouse drag |
| `TRAVEL_CAM_PATH` | `"/TravelCamera"` | USD path for the dynamically created travel camera prim |
| `START_TRANSLATE` | `(120, 200, -180)` | Camera starting position on app launch |
| `START_ROTATE` | `(0, 90, 0)` | Camera starting rotation on app launch |

These can also be overridden via carb settings in the `.kit` file:

```toml
[settings.app.click_travel]
ground_y = 0.0
eye_height = 200.0
```

### Extension structure

```
my_company.click_travel/
├── config/extension.toml     # Declares deps on omni.kit.viewport.window, omni.usd
├── premake5.lua              # Links into build
└── my_company/click_travel/
    ├── __init__.py
    └── extension.py          # ClickTravelExtension class
```

## Web Viewer Modifications

The browser-side code lives in the **web-viewer-sample** repository (separate from kit-app-template). The following files were added or modified:

### Files added

| File | Purpose |
|------|---------|
| `src/WaypointPanel.tsx` | React component: collapsible panel with waypoint teleport buttons |
| `src/WaypointPanel.css` | Glassmorphism styling for the waypoint panel |
| `src/TravelMode.tsx` | React components: `TravelOverlay` (click-to-move cursor) and `TravelToggle` (mode button) |
| `src/TravelMode.css` | Styling for travel overlay, directional arrow, ripple feedback, toggle button |

### Files modified

| File | Changes |
|------|---------|
| `src/StreamOnlyWindow.tsx` | Added state management for waypoints and travel mode; routes all messages through `AppStream.sendMessage`; handles incoming custom events from Kit |
| `stream.config.json` | Fixed `signalingPort` from `49101` to `49100` to match Kit app |

### StreamOnlyWindow message routing

`StreamOnlyWindow.tsx` is the central hub. It:

1. On stream start, sends `requestWaypoints` to Kit (with a 3-second retry poll until waypoints arrive)
2. Receives `waypointsList` from Kit and populates the `WaypointPanel`
3. When a waypoint button is clicked, sends `teleportToWaypoint` with the camera path
4. When travel mode is toggled, sends `enableTravelMode` / `disableTravelMode`
5. When the travel overlay is clicked, sends `travelClick` with NDC coordinates
6. Receives `travelResult` and `travelModeState` from Kit for state sync

### TravelOverlay behavior

When travel mode is active, a transparent overlay (`z-index: 60`) covers the stream:

- **Mouse move**: shows a directional arrow cursor that points from the viewport center toward the mouse position
- **Left click**: computes NDC coordinates from the click position, sends `travelClick`, and shows a green ripple animation (or red flash if the click is above the horizon line at NDC Y < 0.35)
- **Right-click drag**: initiates look-around mode — accumulates mouse deltas and sends throttled `lookDrag` messages (50ms interval) to Kit; the arrow cursor hides during the drag and reappears on release
- **Context menu**: suppressed on right click
- **Mouse leave**: hides the cursor

The overlay has `cursor: none` so the native cursor is hidden; the directional arrow SVG follows the mouse instead.

The look-drag implementation uses `useRef` for stable callback references and registers document-level `mousemove`/`mouseup` listeners to ensure drags continue even when the mouse leaves the overlay bounds.

## Complete Workflow for a New Scene

Follow these steps to set up waypoint navigation and click-to-travel for a new scene. No extension code changes are needed — only the USD scene and a few config values.

### Step 1: Build the scene

Open the Composer and build your scene:

```powershell
.\repo.bat launch usc_composer.kit
```

Save the scene as a `.usda` file (e.g., `C:/Scenes/my_scene.usda`).

### Step 2: Add waypoint cameras

In the Composer, with your scene open:

1. Navigate the viewport to the first location you want as a waypoint
2. **Create > Camera** — this places a camera at the exact current view
3. In the Stage panel, create a root-level Scope named `Waypoints` (**Create > Scope**)
4. Drag the new camera under `/Waypoints`
5. Rename it descriptively (e.g., `Lobby`, `Conference_Room`, `Entrance`). Underscores become spaces in the UI.
6. Repeat for each waypoint
7. **File > Save**

Alternatively, add cameras directly in the `.usda` text file (see "Adding waypoints to a scene" above).

### Step 3: Determine ground plane and eye height

In the Composer, select a floor mesh and check its Y position in the Property panel. This is your `GROUND_Y`. Your `EYE_HEIGHT` should be approximately 170–200 in centimeter-unit scenes (1.7–2.0 meters).

### Step 4: Set the scene path

In `source/apps/my_company.my_viewer_streaming.kit`:

```toml
[settings.app]
content.emptyStageOnStart = false
auto_load_usd = "C:/Scenes/my_scene.usda"
```

Use an absolute path with forward slashes.

### Step 5: Adjust click-to-travel constants

In `source/extensions/my_company.click_travel/my_company/click_travel/extension.py`, update the constants at the top of the file:

```python
GROUND_Y = 0.0          # Y of the walkable floor (check in Composer)
EYE_HEIGHT = 200.0       # camera height above ground (scene units)
START_TRANSLATE = Gf.Vec3d(120, 200, -180)  # starting camera position
START_ROTATE = Gf.Vec3f(0, 90, 0)           # starting camera rotation (pitch, yaw, roll)
```

Set `START_TRANSLATE` to one of your waypoint camera positions so the viewer starts at a sensible location.

### Step 6: Build and launch

```powershell
.\repo.bat build
.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window
```

Wait for `app ready` in the console.

### Step 7: Start the web viewer

In a separate terminal:

```powershell
cd path\to\web-viewer-sample\web-viewer-sample
npm run dev
```

Open `http://localhost:5173` in a Chromium browser.

### Step 8: Verify

1. The waypoint panel should appear in the top-left with buttons for each camera under `/Waypoints`
2. Clicking a waypoint button should instantly switch the view to that camera
3. Clicking "Travel Mode" should show the directional arrow cursor
4. Clicking on the floor in travel mode should animate the camera to that spot

### Checklist for new scenes

- [ ] `/Waypoints` scope exists at root with Camera prims inside
- [ ] Each Camera has `xformOp:translate`, `xformOp:rotateXYZ`, `xformOpOrder`, `focalLength`
- [ ] `auto_load_usd` in the kit file points to the correct absolute path
- [ ] `content.emptyStageOnStart = false` in the kit file
- [ ] `GROUND_Y` in `click_travel/extension.py` matches the actual floor Y
- [ ] `EYE_HEIGHT` is appropriate for the scene scale (200 for cm scenes, 2.0 for meter scenes)
- [ ] `START_TRANSLATE` / `START_ROTATE` match a sensible starting viewpoint
- [ ] `signalingPort` in `web-viewer-sample/stream.config.json` is `49100`
- [ ] Kit app is rebuilt after any extension code changes (`.\repo.bat build`)

## Modifying the Viewer

### To change the stream resolution

Edit these values in `my_company.my_viewer_streaming.kit`:

```toml
[settings.app]
renderer.resolution.width = 1280
renderer.resolution.height = 720
window.width = 1280
window.height = 720
```

### To change the frame rate

```toml
[settings.exts."omni.kit.livestream.app".primaryStream]
targetFps = 30    # change to 60 for higher quality, or lower for bandwidth savings
```

### To re-enable the grid or HUD overlay

Set any of these to `true` in the `[settings.app.viewport.defaults]` section:

```toml
guide.grid.visible = true
hud.visible = true
```

### To add a new extension dependency

1. Add it to the `[dependencies]` section in the `.kit` file
2. Delete the `BEGIN GENERATED PART` block at the bottom of the `.kit` file (the build regenerates it)
3. Run `.\repo.bat build` to resolve and lock versions

### To create a new local extension

1. Create the folder structure under `source/extensions/<name>/`
2. Add a `config/extension.toml` with `[package]` and `[dependencies]`
3. Add a `premake5.lua` to link it into the build (see extension registration section above)
4. Add `"<name>" = {}` to the kit file's `[dependencies]`
5. Run `.\repo.bat build`

## Troubleshooting

### Browser shows the full editor UI

You are likely still connected to an old `my_editor_streaming` session. Kill all Kit processes and reconnect:

```powershell
Get-Process | Where-Object { $_.ProcessName -match "kit" } | Stop-Process -Force
```

Then relaunch the viewer streaming app, **close the browser tab entirely** (don't just refresh), open a new one, and reconnect. The old WebRTC session can be cached by the browser.

### Browser shows a white screen

The WebRTC handshake failed. Check:

1. **Signaling port mismatch** — `signalingPort` in `web-viewer-sample/stream.config.json` must match the Kit app's port (default `49100`).
2. **Kit app not running** — wait for `app ready` in the Kit console before connecting.
3. **Another Kit app using the port** — only one Kit app can use ports 49100/47998. Kill stale Kit processes.

### Browser shows a black screen

The app is streaming but no scene is loaded. Check these in order:

1. **`content.emptyStageOnStart` is still `true`** — set it to `false` in the kit file.
2. **`auto_load_usd` path is wrong** — check the Kit console output for `Failed to open` errors. Use an absolute path.
3. **No `auto_load_usd` set at all** — without this setting the app starts with an empty stage.

### Waypoint panel is empty

The browser hasn't received the waypoint list from Kit. Check:

1. Kit console should show `[waypoint_nav] Found N waypoints` and `Sent N waypoints to browser` on startup.
2. If no waypoints found, verify the scene has a `/Waypoints` scope with Camera prims.
3. The browser polls every 3 seconds until it gets a response — if Kit is slow to start, give it time.

### Travel mode click does nothing

Check Kit console for `[click_travel]` log lines:

- `>>> travelClick received, enabled=True` confirms the message arrived
- `Ray points upward — ignoring` means the click was above the horizon
- `No ground hit` means the ray missed the ground plane (check `GROUND_Y`)
- `Animation aborted: no xformOp:translate` means the active camera doesn't have the expected transform ops

### NVST_R_BUSY errors / stream crashes

The WebRTC stream is being overloaded. Avoid sending too many messages too quickly. If using custom messaging, throttle to no more than ~15 messages per second.

### Viewport navigation is extremely laggy

The scene is likely using path tracing. See "Performance Optimization for Streaming" above. The single biggest fix is forcing RTX Real-Time mode in the kit file: `rtx.rendermode = "RaytracedLighting"`.

### `app ready` never appears

The RTX renderer is compiling shaders. On first launch this can take 20–30 seconds. Subsequent launches use the shader cache and start faster.

### Extension not found

The extension needs a `premake5.lua` in its folder to be linked into the build. Verify it exists and run `.\repo.bat build` again.

### Build fails with "Link cannot be created" (packman error)

Stale stub files in `_build` or `_compiler` block packman from creating junctions. Delete them and rebuild:

```powershell
Remove-Item -Recurse -Force _build, _compiler
.\repo.bat build
```

## Current Configuration (as of April 2026)

### Active settings in `my_company.my_viewer_streaming.kit`

| Setting | Value | Notes |
|---------|-------|-------|
| Resolution | 1280x720 | Lowered from 1920x1080 for streaming performance |
| Render mode | `RaytracedLighting` | Forced via kit file; overrides scene's path tracing |
| DLSS | Enabled (`execMode = 1`) | AI upscaling for free performance |
| Reflection bounces | 1 | Reduced from default 4+ |
| Target FPS | 30 | WebRTC stream target |
| Auto-load scene | `C:/Users/ACADstudent/Downloads/kit-app-template/kit-app-template/test-scenes/warehouse.usda` | **Machine-specific absolute path** — update this if the repo moves |
| `emptyStageOnStart` | `false` | Required for auto-load to work |

### The web viewer is a separate project

The browser-side viewer is **not** part of kit-app-template. It is the [web-viewer-sample](https://github.com/NVIDIA-Omniverse/web-viewer-sample) repository, cloned and run separately:

```powershell
cd path\to\web-viewer-sample
npm run dev
```

It serves a page at `http://localhost:5173` that connects to the Kit app's WebRTC stream (ports 49100/47998).

### Custom extensions

| Extension | Location | Purpose |
|-----------|----------|---------|
| `my_company.viewport_lock` | `source/extensions/my_company.viewport_lock/` | Locks viewport open + auto-loads USD scene via `/app/auto_load_usd` |
| `my_company.waypoint_nav` | `source/extensions/my_company.waypoint_nav/` | Scans `/Waypoints` cameras, sends list to browser, switches viewport camera on teleport |
| `my_company.click_travel` | `source/extensions/my_company.click_travel/` | Click-to-travel (ray cast + `/TravelCamera` animation) and right-click look-around via `lookDrag` messages |

### Web viewer files

| File | Purpose |
|------|---------|
| `src/StreamOnlyWindow.tsx` | Central message hub — routes all Kit↔Browser messages |
| `src/WaypointPanel.tsx` + `.css` | Waypoint button panel UI |
| `src/TravelMode.tsx` + `.css` | Travel overlay + toggle button UI |
| `stream.config.json` | WebRTC connection config (`signalingPort: 49100`) |

## Known Issues and Workarounds (as of April 21, 2026)

### Camera manipulator conflict — solved for waypoints and travel

Kit's `omni.kit.manipulator.camera` continuously controls the active camera's transform. Writing `xformOp:translate` or `xformOp:rotateXYZ` directly on the active camera gets overwritten by the manipulator on the next frame.

**Solution (implemented):** Both waypoints and click-to-travel use the **camera-path-switching** pattern. Instead of writing to the default camera, they switch `vp_api.camera_path` to a camera prim owned by the extension (`/Waypoints/<name>` for waypoints, `/TravelCamera` for travel). Because the manipulator resets its state when the camera path changes, the extension's writes take effect. Travel animation runs on `/TravelCamera` after the switch, so there is no conflict during the smoothstep interpolation.

### Look-drag latency over WebRTC

Right-click look-around works by sending throttled `lookDrag` messages over WebRTC (every 50ms). The total latency is: mouse event → 50ms throttle batch → WebRTC send → Kit receive → USD rotation write → frame render → WebRTC encode → browser decode. At ~100-200ms round-trip, the look-around feels noticeably less responsive than native desktop 3D viewers. Lowering the throttle below 50ms risks `NVST_R_BUSY` stream errors.

### Click-to-travel ground plane is hardcoded

The ray intersection uses a flat infinite plane at `GROUND_Y`. Scenes with uneven floors, multiple levels, or floor geometry that doesn't align with Y=0 will have incorrect travel destinations. A more robust approach would use USD physics ray casting against actual scene geometry.

### Waypoint coordinates must be authored per scene

The extension auto-discovers Camera prims under `/Waypoints`, but the coordinates must be correct for the specific scene geometry. Use the Composer to place cameras at the exact desired views rather than guessing coordinates.
