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
│       ├── my_company.waypoint_nav/               # Custom ext: waypoint teleport UI overlay
│       │   ├── config/extension.toml
│       │   ├── premake5.lua
│       │   └── my_company/waypoint_nav/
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

## Waypoint Navigation

The `my_company.waypoint_nav` extension renders a floating "Waypoints" panel in the top-left of the viewport. Each button teleports the camera to a predefined location in the scene. Because the panel is rendered inside the Kit viewport, it is streamed via WebRTC and is clickable in the browser — no web-side code changes needed.

### How it works

1. The extension scans the USD stage for **Camera prims** under a `/Waypoints` scope
2. For each camera found, it creates a styled button in an `omni.ui.Window` overlay
3. Clicking a button copies that waypoint camera's translate, rotation, and focal length onto the active viewport camera

The extension auto-discovers cameras on startup and whenever a new stage is opened. No hardcoded waypoint lists — the scene file is the single source of truth.

### Adding waypoints to a scene (editing the USDA)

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

Add or remove as many cameras as needed. The extension picks up all of them automatically.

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

### Using waypoints with a new scene

No code changes are needed. Just:

1. Add a `/Waypoints` scope with Camera prims to your new scene (using either method above)
2. Update the scene path in the kit file:
   ```toml
   [settings.app]
   auto_load_usd = "C:/path/to/your/new_scene.usd"
   ```
3. Rebuild and launch: `.\repo.bat build` then `.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window`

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

### Current waypoints in `warehouse.usda`

| Waypoint | Position | Rotation | Focal Length | Description |
|----------|----------|----------|-------------|-------------|
| Overview | (6700, 7000, 11200) | (-28, 30, 0) | 18mm | Elevated wide shot of entire warehouse |
| Entrance | (200, 250, -800) | (-5, 180, 0) | 24mm | Ground level looking into entrance |
| Floor Center | (120, 200, -180) | (0, 90, 0) | 18mm | Inside warehouse at floor level |
| Roof View | (300, 2500, 400) | (-70, 45, 0) | 15mm | Bird's-eye overhead view |
| Corner Rail | (-200, 180, 200) | (-10, -30, 0) | 35mm | Close-up of corner railing |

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

### Browser shows a black screen

The app is streaming but no scene is loaded. Check these in order:

1. **`content.emptyStageOnStart` is still `true`** — set it to `false` in the kit file.
2. **`auto_load_usd` path is wrong** — check the Kit console output for `Failed to open` errors. The `${app}` variable resolves to `_build/windows-x86_64/release/apps`, not the repo root. Use an absolute path.
3. **No `auto_load_usd` set at all** — without this setting the app starts with an empty stage. See "Loading a USD Scene on Startup" above.

### Viewport navigation is extremely laggy

The scene is likely using path tracing. See "Performance Optimization for Streaming" above. The single biggest fix is forcing RTX Real-Time mode in the kit file: `rtx.rendermode = "RaytracedLighting"`.

### `app ready` never appears

The RTX renderer is compiling shaders. On first launch this can take 20–30 seconds. Subsequent launches use the shader cache and start faster.

### Extension not found: `my_company.viewport_lock`

The extension needs a `premake5.lua` in its folder to be linked into the build. Verify that `source/extensions/my_company.viewport_lock/premake5.lua` exists and run `.\repo.bat build` again.

### Viewport closed during session

This should auto-recover within 2 seconds thanks to the watchdog in `my_company.viewport_lock`. If it does not, restart the Kit app.

### Build fails with "Link cannot be created" (packman error)

Stale stub files in `_build` or `_compiler` block packman from creating junctions. Delete them and rebuild:

```powershell
Remove-Item -Recurse -Force _build, _compiler
.\repo.bat build
```

### `repo.bat launch` shows interactive menu error ("NoConsoleScreenBufferError")

Always specify the app name explicitly to skip the interactive picker:

```powershell
.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window
```

The interactive picker uses `prompt_toolkit` which requires a native Windows console and fails in some terminal emulators.

## Current Configuration (as of April 2026)

This section captures the current working state so future conversations have full context.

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

It serves a page at `http://localhost:5173` that connects to the Kit app's WebRTC stream (ports 49100/47998). The web viewer only needs to be running — it auto-discovers the stream on localhost.

### Test scene: `warehouse.usda`

Located at `test-scenes/warehouse.usda`. Contains:

- **Isaac Warehouse** — loaded as a payload from `https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/ArchVis/Industrial/Stages/IsaacWarehouse.usd` (downloads on first open)
- **Corner railing** — also a CDN payload
- **Dome light** (color temp 6250K, exposure 9) + **Distant light** (color temp 7250K, exposure 12)
- **Ground plane** with physics collision
- **Perspective camera** at elevated angle looking toward the warehouse center
- Scene uses `metersPerUnit = 0.01` (centimeters) and `upAxis = "Y"`

The CDN assets may take a moment to download on first launch. Subsequent launches use the local cache.

### Available Kit apps

| App | Command | Purpose |
|-----|---------|---------|
| `usc_composer.kit` | `.\repo.bat launch usc_composer.kit` | Full Omniverse editor for building scenes (Stage, Property, Content Browser, Create menu) |
| `my_company.my_editor.kit` | `.\repo.bat launch my_company.my_editor.kit` | Base editor without streaming |
| `my_company.my_editor_streaming.kit` | `.\repo.bat launch my_company.my_editor_streaming.kit -- --no-window` | Streams the full editor UI (panels + viewport) to browser |
| `my_company.my_viewer_streaming.kit` | `.\repo.bat launch my_company.my_viewer_streaming.kit -- --no-window` | Streams viewport only (no editor UI) to browser |

Only one Kit app can use the WebRTC ports (49100/47998) at a time. Kill any running Kit process before launching another: `Get-Process | Where-Object { $_.ProcessName -match "kit" } | Stop-Process -Force`

### Custom extensions in this repo

| Extension | Location | Used by | Purpose |
|-----------|----------|---------|---------|
| `my_company.waypoint_nav` | `source/extensions/my_company.waypoint_nav/` | Viewer streaming | Overlay UI with buttons to teleport camera to waypoint locations (see "Waypoint Navigation" above) |
| `my_company.viewport_lock` | `source/extensions/my_company.viewport_lock/` | Viewer streaming | Locks viewport open + auto-loads USD scene via `/app/auto_load_usd` |
| `my_company.scene_level_selection` | `extensions/scene_level_selection/` | Composer | UI slider to select scene prims by hierarchy depth |
| `my_company.snap_to_object` | `source/extensions/my_company.snap_to_object/` | Composer | Snap-to-object tool (has a known `get_keyboard` API error on current Kit SDK) |
| `my_company.random_mesh_color` | `source/extensions/my_company.random_mesh_color/` | Composer | Randomizes mesh colors |
| `my_company.random_mesh_texture` | `source/extensions/my_company.random_mesh_texture/` | Composer | Randomizes mesh textures |
| `my_company.click_travel` | `source/extensions/my_company.click_travel/` | Viewer streaming | Click-to-travel: casts a ray from click point to ground plane, animates camera to hit location |

## Known Issues (as of April 21, 2026)

The streaming pipeline is functional — the Kit app launches, the WebRTC stream reaches the browser, and the custom UI (waypoint panel, travel mode toggle) renders correctly. However, **none of the scene traversal features actually work**. The camera does not move when waypoint buttons are clicked, and click-to-travel has no visible effect. The problems fall into three categories.

### 1. Camera manipulator conflict (likely root cause for both features)

Both `waypoint_nav` and `click_travel` move the camera by directly writing `xformOp:translate` and `xformOp:rotateXYZ` on the viewport camera prim (`/OmniverseKit_Persp`). Kit's `omni.kit.manipulator.camera` extension maintains its own internal state for the active camera — center of interest, orbit distance, orientation — and recalculates the camera transform every frame from that state. When extension code writes new xformOp values, the manipulator immediately overwrites them on the next frame update because its internal target hasn't changed.

This is the single most likely reason both features appear to do nothing: the xformOps are being set correctly, but the manipulator stomps them within one frame.

**Evidence:**
- The code in both extensions is structurally correct (reads waypoint xform, writes to viewport camera xform)
- The Kit console shows no errors from either extension
- The camera simply doesn't move — consistent with values being overwritten, not with values failing to be set

**Potential fixes to investigate:**
- Use the viewport API's `set_camera_target()` / `set_camera_position()` methods instead of raw xformOp writes, so the manipulator's internal state updates too
- Temporarily disable `omni.kit.manipulator.camera` during teleport/animation, re-enable after
- Update the manipulator's `omni:kit:centerOfInterest` attribute on the camera prim alongside the translate/rotate, so the manipulator's orbit target matches the new position
- Use `omni.kit.viewport.utility.frame_viewport_selection()` or similar high-level API that properly notifies the manipulator

### 2. WebRTC messaging may not be delivering events

The browser sends JSON messages via `AppStreamer.sendMessage()` and the Kit side registers event observers via `carb.eventdispatcher`. We have **not confirmed** that messages actually flow in either direction:

- **Browser → Kit:** The web viewer sends `{ event_type: "teleportToWaypoint", payload: { camera_path: "..." } }`. The Kit `omni.kit.livestream.messaging` extension is supposed to parse this JSON and dispatch it as a carb event. But the exact format the messaging bridge expects (field names, nesting) has not been verified against its actual implementation. If the bridge expects a different JSON structure, events would silently be dropped.

- **Kit → Browser:** The waypoint extension dispatches a `waypointsList` event on startup. If the browser never receives this, the waypoint panel would be empty (which the user would see as "waypoints don't work"). The `_onStreamStarted` callback in `StreamOnlyWindow.tsx` sends `requestWaypoints`, but if the initial `waypointsList` push already fired before the browser connected, and the request message doesn't reach Kit, the panel stays empty.

**What to check:**
- Open browser DevTools console: are there `console.log` messages from `_handleCustomEvent` showing received events?
- Check Kit log file (`~/.nvidia-omniverse/logs/Kit/My Viewer Streaming/0.1/`) for `[waypoint_nav]` or `[click_travel]` info/warn entries that confirm events were received
- Add temporary `carb.log_warn()` calls at the top of every event handler to confirm they fire

### 3. Web viewer signaling port was wrong

`stream.config.json` had `signalingPort: 49101` but the Kit app uses port `49100` (configured in the `.kit` file). This was fixed during this session by changing the value to `49100`. Without this fix, the WebRTC handshake fails entirely and the browser shows a white screen with only the locally-rendered React UI (travel toggle, waypoint panel).

**Fixed in:** `web-viewer-sample/web-viewer-sample/stream.config.json`

### 4. Click-to-travel ground plane assumptions may be wrong

The `click_travel` extension hardcodes `GROUND_Y = 0.0` and `EYE_HEIGHT = 200.0` (2 meters in the scene's centimeter units). The ray-ground intersection assumes a flat infinite plane at Y=0. Issues:

- The IsaacWarehouse payload has its own internal geometry — the actual walkable floor surfaces may not align with Y=0 in the composed scene
- The warehouse Xform is translated to `(122.97, 0, -184.39)`, so the warehouse origin is offset, but floor height should still be near Y=0 if the asset was authored that way
- The `metersPerUnit = 0.01` (centimeters) means `EYE_HEIGHT = 200.0` = 2 meters, which is reasonable, but only if the ground plane assumption is correct

### 5. Waypoint coordinates are unverified

The five waypoint cameras in `warehouse.usda` were added with manually chosen coordinates. They have not been validated against the actual loaded warehouse geometry:

| Waypoint | Translate | Concern |
|----------|-----------|---------|
| Overview | (6700, 7000, 11200) | Very far from warehouse origin — may be outside the loaded geometry entirely |
| Entrance | (200, 250, -800) | Plausible but unverified against actual entrance location |
| Floor Center | (120, 200, -180) | Near the warehouse Xform origin — most likely to be correct |
| Roof View | (300, 2500, 400) | 25 meters up — should be above the warehouse, but the roof height is unknown |
| Corner Rail | (-200, 180, 200) | Near the CornerRail asset at (54.6, 0, -15.7), but offset significantly |

The coordinates were estimated, not captured from actual viewport positions in the Composer. The recommended workflow is to use the Composer to navigate to each desired view, place cameras there, then copy the resulting transforms into the USDA.

### Summary: what to fix next

| Priority | Issue | Effort |
|----------|-------|--------|
| **P0** | Camera manipulator conflict — xformOp writes are overridden | Medium — need to find the right Kit API to move the camera without fighting the manipulator |
| **P0** | Verify messaging is flowing — add logging on both sides | Low — add console.log / carb.log_warn in handlers |
| **P1** | Validate waypoint coordinates in the Composer | Low — open scene in Composer, fly to each position, record actual transforms |
| **P1** | Verify ground plane Y=0 assumption | Low — check in Composer where the warehouse floor mesh actually sits |
| **Done** | Fix signaling port mismatch (49101 → 49100) | Done |
