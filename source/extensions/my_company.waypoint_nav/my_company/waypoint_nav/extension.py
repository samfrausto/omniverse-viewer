"""
Waypoint Navigation extension.

Scans the USD stage for Camera prims under /Waypoints and exposes them to the
browser via WebRTC messaging.  The browser sends teleport requests back over
the same channel; this extension moves the active viewport camera accordingly.
"""

import math
import omni.ext
import omni.usd
import omni.kit.app
import carb
import carb.events
import carb.settings
from carb.eventdispatcher import get_eventdispatcher
from pxr import Usd, UsdGeom, Gf
import asyncio

try:
    import omni.kit.livestream.messaging as messaging
except ImportError:
    messaging = None
    carb.log_warn("[waypoint_nav] omni.kit.livestream.messaging not available")

WAYPOINTS_SCOPE = "/Waypoints"
COI_DISTANCE = 1000.0

OUTGOING_EVENTS = ["waypointsList"]
INCOMING_EVENTS = {
    "requestWaypoints": "_on_request_waypoints",
    "teleportToWaypoint": "_on_teleport_request",
}


def _get_camera_focal_length(camera_prim):
    cam = UsdGeom.Camera(camera_prim)
    fl_attr = cam.GetFocalLengthAttr()
    if fl_attr and fl_attr.HasValue():
        return fl_attr.Get()
    return 18.0


def _forward_from_euler_xyz(pitch_deg, yaw_deg, roll_deg):
    """Compute the world-space forward vector (-Z in camera space) from Euler XYZ."""
    pitch = math.radians(pitch_deg)
    yaw = math.radians(yaw_deg)
    fx = -math.sin(yaw) * math.cos(pitch)
    fy = math.sin(pitch)
    fz = -math.cos(yaw) * math.cos(pitch)
    return Gf.Vec3d(fx, fy, fz)


class WaypointNavExtension(omni.ext.IExt):
    def on_startup(self, ext_id):
        self._waypoints = []
        self._stage_event_sub = None
        self._msg_subs = []

        self._register_messaging()
        asyncio.ensure_future(self._deferred_init())

    def _register_messaging(self):
        """Register event types with the livestream messaging layer."""
        ed = get_eventdispatcher()

        for name in OUTGOING_EVENTS:
            if messaging:
                messaging.register_event_type_to_send(name)
            omni.kit.app.register_event_alias(
                carb.events.type_from_string(name), name
            )

        for name, method_name in INCOMING_EVENTS.items():
            omni.kit.app.register_event_alias(
                carb.events.type_from_string(name), name
            )
            handler = getattr(self, method_name)
            self._msg_subs.append(
                ed.observe_event(
                    observer_name=f"WaypointNav:{name}",
                    event_name=name,
                    on_event=handler,
                )
            )

    async def _deferred_init(self):
        """Wait for the stage to be loaded before scanning for waypoints."""
        app = omni.kit.app.get_app()
        for _ in range(60):
            await app.next_update_async()
            ctx = omni.usd.get_context()
            stage = ctx.get_stage()
            if stage and stage.GetPrimAtPath(WAYPOINTS_SCOPE).IsValid():
                break

        self._scan_waypoints()
        self._send_waypoints()

        ctx = omni.usd.get_context()
        self._stage_event_sub = ctx.get_stage_event_stream().create_subscription_to_pop(
            self._on_stage_event
        )

    def _on_stage_event(self, event):
        if event.type == int(omni.usd.StageEventType.OPENED):
            asyncio.ensure_future(self._on_stage_opened())

    async def _on_stage_opened(self):
        app = omni.kit.app.get_app()
        for _ in range(10):
            await app.next_update_async()
        self._scan_waypoints()
        self._send_waypoints()

    def _scan_waypoints(self):
        """Find all Camera prims under /Waypoints."""
        self._waypoints = []
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return

        scope_prim = stage.GetPrimAtPath(WAYPOINTS_SCOPE)
        if not scope_prim.IsValid():
            carb.log_warn(f"[waypoint_nav] No scope found at {WAYPOINTS_SCOPE}")
            return

        for child in scope_prim.GetChildren():
            if child.IsA(UsdGeom.Camera):
                name = child.GetName().replace("_", " ")
                self._waypoints.append({
                    "name": name,
                    "path": str(child.GetPath()),
                })

        carb.log_warn(f"[waypoint_nav] Found {len(self._waypoints)} waypoints: "
                       f"{[w['name'] for w in self._waypoints]}")

    # ------------------------------------------------------------------
    # Messaging (Kit <-> Browser)
    # ------------------------------------------------------------------

    def _send_waypoints(self):
        """Push the waypoint list to the browser."""
        if not self._waypoints:
            carb.log_warn("[waypoint_nav] _send_waypoints called but list is empty")
            return
        get_eventdispatcher().dispatch_event(
            "waypointsList",
            payload={"waypoints": self._waypoints},
        )
        carb.log_warn(f"[waypoint_nav] Sent {len(self._waypoints)} waypoints to browser")

    def _on_request_waypoints(self, event=None):
        """Browser asked for the waypoint list."""
        carb.log_warn("[waypoint_nav] >>> requestWaypoints received from browser")
        self._send_waypoints()

    def _on_teleport_request(self, event):
        """Browser asked to teleport to a waypoint."""
        carb.log_warn(f"[waypoint_nav] >>> teleportToWaypoint received, "
                       f"payload={event.payload if hasattr(event, 'payload') else 'NO PAYLOAD'}")
        camera_path = None
        if hasattr(event, "payload"):
            camera_path = event.payload.get("camera_path")
        if not camera_path:
            carb.log_warn("[waypoint_nav] teleportToWaypoint missing camera_path")
            return
        self._teleport_to(camera_path)

    # ------------------------------------------------------------------
    # Camera teleport
    # ------------------------------------------------------------------

    def _teleport_to(self, camera_path: str):
        """Switch the viewport to render from the waypoint camera directly."""
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return

        wp_prim = stage.GetPrimAtPath(camera_path)
        if not wp_prim.IsValid():
            carb.log_warn(f"[waypoint_nav] Camera not found: {camera_path}")
            return

        try:
            from omni.kit.viewport.utility import get_active_viewport
            vp_api = get_active_viewport()
        except ImportError:
            carb.log_error("[waypoint_nav] Could not get active viewport")
            return

        if vp_api is None:
            return

        vp_api.camera_path = camera_path
        carb.log_warn(f"[waypoint_nav] Switched viewport camera to {camera_path}")

    def on_shutdown(self):
        self._stage_event_sub = None
        self._msg_subs.clear()
        self._waypoints = []
