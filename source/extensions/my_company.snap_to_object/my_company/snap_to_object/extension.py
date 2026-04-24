# SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: LicenseRef-NvidiaProprietary

"""
Snap to Object extension.

Snap selected object(s) onto a target object.
- Point to point: pick a point on the mesh to move and snap it to a point on the target mesh.
"""

import carb
import omni.appwindow
import omni.ext
import omni.kit.app
import omni.ui as ui
import omni.usd
from omni.kit.menu.utils import MenuItemDescription, add_menu_items, remove_menu_items
from omni.kit.viewport.utility import (
    frame_viewport_prims,
    get_active_viewport,
    get_active_viewport_camera_string,
    get_active_viewport_window,
)
from pxr import Gf, Sdf, Usd, UsdGeom

try:
    import omni.kit.raycast.query as raycast_query
    _RAYCAST_AVAILABLE = True
except Exception:
    _RAYCAST_AVAILABLE = False


# Point-on-mesh options (no vertex index)
SOURCE_OPTIONS = ["Pick on surface", "BBox center", "BBox bottom", "BBox top"]
TARGET_OPTIONS = ["Pick on surface", "Closest on surface", "BBox center", "BBox top"]

def _source_mode_from_index(i):
    if i == 0: return "Source: Pick on surface"
    if i == 1: return "Source: BBox center"
    if i == 2: return "Source: BBox bottom"
    return "Source: BBox top"

def _target_mode_from_index(i):
    if i == 0: return "Target: Pick on surface"
    if i == 1: return "Target: Closest on surface"
    if i == 2: return "Target: BBox center"
    return "Target: BBox top"


def _get_world_transform(prim):
    """Return world transform matrix for prim (identity if not xformable)."""
    if not prim:
        return Gf.Matrix4d(1)
    xform = UsdGeom.Xformable(prim)
    return xform.ComputeLocalToWorldTransform(Usd.TimeCode.Default())


def _get_parent_world_inverse(stage, prim):
    """Return parent's world transform inverse, or identity if no parent."""
    parent = prim.GetParent()
    if not parent or parent.GetPath() == "/":
        return Gf.Matrix4d(1)
    return _get_world_transform(parent).GetInverse()


def _get_world_bbox(stage, prim_paths, bbox_cache):
    """Return union world bbox (Gf.BBox3d) for the given prims."""
    result = None
    for path in prim_paths:
        prim = stage.GetPrimAtPath(path)
        if not prim:
            continue
        box = bbox_cache.ComputeWorldBound(prim)
        if result is None:
            result = box
        else:
            result = Gf.BBox3d.Combine(result, box)
    return result


def _get_translate_op(xformable):
    """Get the first translate op, or None."""
    for op in xformable.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            return op
    return None


def _set_prim_world_translation(stage, prim, new_world_translation):
    """Set prim's transform so its world-space origin becomes new_world_translation."""
    xform = UsdGeom.Xformable(prim)
    parent_inv = _get_parent_world_inverse(stage, prim)
    # Build new world matrix: same rotation/scale as current, new translation
    current_world = _get_world_transform(prim)
    new_world = Gf.Matrix4d(current_world)
    new_world.SetTranslateOnly(Gf.Vec3d(new_world_translation))
    new_local = parent_inv * new_world
    new_local_translation = new_local.ExtractTranslation()
    translate_op = _get_translate_op(xform)
    if translate_op:
        translate_op.Set(new_local_translation)
    else:
        xform.AddTranslateOp(UsdGeom.XformOp.PrecisionDouble).Set(new_local_translation)


def _closest_point_on_triangle(p, a, b, c):
    """Closest point on triangle (a,b,c) to point p. a,b,c and p are Gf.Vec3d."""
    ab = b - a
    ac = c - a
    ap = p - a
    n = Gf.Cross(ab, ac)
    if Gf.Dot(n, n) < 1e-20:
        return a
    # Project p onto plane of triangle
    t = Gf.Dot(n, a - p) / Gf.Dot(n, n)
    q = p + n * t
    # Barycentric: q = a + u*ab + v*ac
    v0 = ac
    v1 = ab
    d00 = Gf.Dot(v0, v0)
    d01 = Gf.Dot(v0, v1)
    d11 = Gf.Dot(v1, v1)
    qa = q - a
    denom = d00 * d11 - d01 * d01
    if abs(denom) < 1e-20:
        return a
    u = (d00 * Gf.Dot(qa, v1) - d01 * Gf.Dot(qa, v0)) / denom
    v = (d11 * Gf.Dot(qa, v0) - d01 * Gf.Dot(qa, v1)) / denom
    if u >= 0 and v >= 0 and u + v <= 1:
        return a + ab * u + ac * v
    # Clamp to edges
    def clamp_segment(p_, a_, b_):
        ab_ = b_ - a_
        t_ = Gf.Dot(p_ - a_, ab_) / max(Gf.Dot(ab_, ab_), 1e-20)
        t_ = max(0, min(1, t_))
        return a_ + ab_ * t_
    q_ab = clamp_segment(q, a, b)
    q_bc = clamp_segment(q, b, c)
    q_ca = clamp_segment(q, c, a)
    d_ab = Gf.Dot(p - q_ab, p - q_ab)
    d_bc = Gf.Dot(p - q_bc, p - q_bc)
    d_ca = Gf.Dot(p - q_ca, p - q_ca)
    if d_ab <= d_bc and d_ab <= d_ca:
        return q_ab
    if d_bc <= d_ca:
        return q_bc
    return q_ca


def _mesh_world_triangles(stage, mesh_prim):
    """Yield (a, b, c) world-space triangle vertices for a UsdGeom.Mesh."""
    if not mesh_prim or not mesh_prim.IsA(UsdGeom.Mesh):
        return
    mesh = UsdGeom.Mesh(mesh_prim)
    points_attr = mesh.GetPointsAttr()
    if not points_attr:
        return
    points = points_attr.Get()
    if not points:
        return
    world = _get_world_transform(mesh_prim)
    face_counts = mesh.GetFaceVertexCountsAttr().Get() if mesh.GetFaceVertexCountsAttr() else []
    face_indices = mesh.GetFaceVertexIndicesAttr().Get() if mesh.GetFaceVertexIndicesAttr() else []
    idx = 0
    for count in face_counts:
        if count < 3:
            idx += count
            continue
        for i in range(1, count - 1):
            i0 = face_indices[idx]
            i1 = face_indices[idx + i]
            i2 = face_indices[idx + i + 1]
            if i0 < len(points) and i1 < len(points) and i2 < len(points):
                a = world.Transform(Gf.Vec3d(*points[i0]))
                b = world.Transform(Gf.Vec3d(*points[i1]))
                c = world.Transform(Gf.Vec3d(*points[i2]))
                yield (a, b, c)
        idx += count


def _closest_point_on_mesh(stage, mesh_prim, world_point):
    """Return closest point on mesh surface (world space)."""
    best = None
    best_dist_sq = float("inf")
    for (a, b, c) in _mesh_world_triangles(stage, mesh_prim):
        q = _closest_point_on_triangle(
            Gf.Vec3d(*world_point),
            Gf.Vec3d(*a),
            Gf.Vec3d(*b),
            Gf.Vec3d(*c),
        )
        d = Gf.Vec3d(*world_point) - q
        dist_sq = Gf.Dot(d, d)
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best = q
    return best


def _bbox_world_range(bbox):
    """Return world-space min/max (Gf.Vec3d) from a Gf.BBox3d (handles oriented boxes)."""
    r = bbox.ComputeAlignedRange()
    return r.GetMin(), r.GetMax()


def _get_selection_bbox_center(stage):
    """If exactly one prim is selected, return its world bbox center as (x,y,z); else None."""
    ctx = omni.usd.get_context()
    sel = ctx.get_selection()
    paths = list(sel.get_selected_prim_paths())
    if len(paths) != 1 or stage is None:
        return None
    prim = stage.GetPrimAtPath(paths[0])
    if not prim:
        return None
    bbox_cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), includedPurposes=[UsdGeom.Tokens.default_])
    bbox = bbox_cache.ComputeWorldBound(prim)
    mn, mx = _bbox_world_range(bbox)
    cx = (mn[0] + mx[0]) * 0.5
    cy = (mn[1] + mx[1]) * 0.5
    cz = (mn[2] + mx[2]) * 0.5
    return (cx, cy, cz)


def _get_prim_bbox_center_and_radius(stage, prim_path):
    """Return (center_tuple, radius) for a prim's world bbox; (None, 0.5) if invalid."""
    if stage is None or prim_path is None:
        return None, 0.5
    prim = stage.GetPrimAtPath(prim_path)
    if not prim:
        return None, 0.5
    bbox_cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), includedPurposes=[UsdGeom.Tokens.default_])
    bbox = bbox_cache.ComputeWorldBound(prim)
    mn, mx = _bbox_world_range(bbox)
    cx = (mn[0] + mx[0]) * 0.5
    cy = (mn[1] + mx[1]) * 0.5
    cz = (mn[2] + mx[2]) * 0.5
    diag = ((mx[0] - mn[0]) ** 2 + (mx[1] - mn[1]) ** 2 + (mx[2] - mn[2]) ** 2) ** 0.5
    radius = max(diag * 0.2, 1.0)
    return (cx, cy, cz), radius


def _get_selection_bbox_center_and_radius(stage):
    """If exactly one prim is selected, return (center_tuple, radius) for a visible indicator; else (None, 0.5)."""
    paths = list(omni.usd.get_context().get_selection().get_selected_prim_paths())
    if len(paths) != 1 or stage is None:
        return None, 0.5
    return _get_prim_bbox_center_and_radius(stage, paths[0])


def _get_point_on_prim(stage, prim_path, bbox_cache, mode_str, query_point=None):
    """
    Get world-space point on a prim. mode_str: "Source: BBox center/bottom/top", "Target: Closest on surface", "Target: BBox center/top".
    query_point: for "Target: Closest on surface", the world point to find closest from.
    """
    prim = stage.GetPrimAtPath(prim_path)
    if not prim:
        return None
    if "Pick on surface" in mode_str:
        return None  # Caller must pass picked_source/picked_target
    bbox = bbox_cache.ComputeWorldBound(prim)
    mn, mx = _bbox_world_range(bbox)
    cx = (mn[0] + mx[0]) * 0.5
    cy = (mn[1] + mx[1]) * 0.5
    cz = (mn[2] + mx[2]) * 0.5
    if "BBox center" in mode_str:
        return Gf.Vec3d(cx, cy, cz)
    if "BBox bottom" in mode_str:
        return Gf.Vec3d(cx, mn[1], cz)
    if "BBox top" in mode_str:
        return Gf.Vec3d(cx, mx[1], cz)
    if "Closest" in mode_str and query_point is not None and prim.IsA(UsdGeom.Mesh):
        return _closest_point_on_mesh(stage, prim, query_point)
    return None


def _snap_point_to_point(stage, to_move_paths, target_path, bbox_cache, source_mode_str, target_mode_str, picked_source=None, picked_target=None):
    """
    Compute world delta so that the chosen source point coincides with the chosen target point.
    If picked_source/picked_target are provided and mode is "Pick on surface", use those.
    """
    if not to_move_paths:
        return None
    source_prim_path = to_move_paths[0]
    if "Pick on surface" in source_mode_str and picked_source is not None:
        source_point = Gf.Vec3d(picked_source[0], picked_source[1], picked_source[2])
    else:
        source_point = _get_point_on_prim(stage, source_prim_path, bbox_cache, source_mode_str, None)
    if source_point is None:
        return None
    if "Pick on surface" in target_mode_str and picked_target is not None:
        target_point = Gf.Vec3d(picked_target[0], picked_target[1], picked_target[2])
    else:
        query = (source_point[0], source_point[1], source_point[2]) if "Closest" in target_mode_str else None
        target_point = _get_point_on_prim(stage, target_path, bbox_cache, target_mode_str, query)
    if target_point is None:
        return None
    return Gf.Vec3d(target_point) - Gf.Vec3d(source_point)


# Sentinel for invalid window position (omni.ui can use this when position is not set)
_WINDOW_POSITION_INVALID = -1000000.0
# Paths for source and target point indicators (under /World so viewport shows them)
_SNAP_INDICATORS_SCOPE = "/World/SnapToObjectIndicators"
_SOURCE_POINT_PATH = "/World/SnapToObjectIndicators/SourcePoint"
_TARGET_POINT_PATH = "/World/SnapToObjectIndicators/TargetPoint"
# Legacy single highlight (cleared when using source/target)
_PICK_HIGHLIGHT_PATH = "/SnapToObjectPickHighlight"


def _get_viewport_api_from_window(viewport_window):
    """Get ViewportAPI from the viewport window (viewport_api or viewport_widget.viewport_api)."""
    if viewport_window is None:
        return None
    api = getattr(viewport_window, "viewport_api", None)
    if api is not None:
        return api
    widget = getattr(viewport_window, "viewport_widget", None)
    if widget is not None:
        return getattr(widget, "viewport_api", None)
    return None


def _normalized_to_viewport_local(norm_x, norm_y, viewport_window):
    """
    Convert normalized (0-1) window coordinates to viewport-local. Assumes viewport fills the window.
    Returns (local_x, local_y, width, height) or None.
    """
    if viewport_window is None:
        return None
    width = getattr(viewport_window, "width", None) or 0
    height = getattr(viewport_window, "height", None) or 0
    if width <= 0 or height <= 0:
        return None
    local_x = max(0, min(norm_x * width, width - 1e-6))
    local_y = max(0, min(norm_y * height, height - 1e-6))
    return (local_x, local_y, width, height)


def _mouse_to_viewport_local(mouse_x, mouse_y, viewport_window, norm_x=None, norm_y=None):
    """
    Convert screen/window mouse coordinates to viewport-local (0..width, 0..height).
    If norm_x, norm_y are provided (0-1 range), use them when pixel conversion fails.
    Returns (local_x, local_y, width, height) or None if viewport_window is missing.
    """
    if viewport_window is None:
        return None
    width = getattr(viewport_window, "width", None) or 0
    height = getattr(viewport_window, "height", None) or 0
    if width <= 0 or height <= 0:
        return None
    pos_x = getattr(viewport_window, "position_x", _WINDOW_POSITION_INVALID)
    pos_y = getattr(viewport_window, "position_y", _WINDOW_POSITION_INVALID)
    if pos_x > _WINDOW_POSITION_INVALID and pos_y > _WINDOW_POSITION_INVALID:
        local_x = mouse_x - pos_x
        local_y = mouse_y - pos_y
    else:
        try:
            app_window = omni.appwindow.get_default_app_window()
            if app_window:
                win_x, win_y = app_window.get_position()
                app_w = app_window.get_width() or width
                app_h = app_window.get_height() or height
                if app_w > 0 and app_h > 0:
                    norm_x_calc = (mouse_x - win_x) / app_w
                    norm_y_calc = (mouse_y - win_y) / app_h
                    local_x = norm_x_calc * width
                    local_y = norm_y_calc * height
                elif norm_x is not None and norm_y is not None:
                    local_x = norm_x * width
                    local_y = norm_y * height
                else:
                    local_x, local_y = mouse_x, mouse_y
            elif norm_x is not None and norm_y is not None:
                local_x = norm_x * width
                local_y = norm_y * height
            else:
                local_x, local_y = mouse_x, mouse_y
        except Exception:
            if norm_x is not None and norm_y is not None:
                local_x = norm_x * width
                local_y = norm_y * height
            else:
                local_x, local_y = mouse_x, mouse_y
    if not (0 <= local_x < width and 0 <= local_y < height):
        if norm_x is not None and norm_y is not None:
            local_x = max(0, min(norm_x * width, width - 1e-6))
            local_y = max(0, min(norm_y * height, height - 1e-6))
        else:
            return None
    return (local_x, local_y, width, height)


def _ensure_world_scope(stage, scope_path):
    """Ensure a scope prim exists (e.g. /World, /World/SnapToObjectIndicators)."""
    if stage.GetPrimAtPath(scope_path):
        return True
    parts = [p for p in scope_path.strip("/").split("/") if p]
    for i, p in enumerate(parts):
        path = "/" + "/".join(parts[: i + 1])
        if not stage.GetPrimAtPath(path):
            kind = "Xform" if path == "/World" else "Scope"
            stage.DefinePrim(path, kind)
    return stage.GetPrimAtPath(scope_path) is not None


def _show_point_indicator(stage, path, world_pos, radius=0.5, color_rgb=(1, 1, 0)):
    """Create or update a sphere at world_pos to show a picked point. Creates on session layer so it is visible."""
    if stage is None or world_pos is None:
        carb.log_warn("[SnapToObject] Cannot show indicator: stage or world_pos is None")
        return
    try:
        session = stage.GetSessionLayer()
        with Usd.EditContext(stage, session):
            scope_path = _SNAP_INDICATORS_SCOPE
            if not stage.GetPrimAtPath(scope_path):
                stage.DefinePrim(scope_path, "Scope")
            prim = stage.GetPrimAtPath(path)
            if not prim:
                sphere = UsdGeom.Sphere.Define(stage, path)
                prim = sphere.GetPrim()
                carb.log_info(f"[SnapToObject] Created indicator prim: {path}")
            else:
                sphere = UsdGeom.Sphere(prim)
            if not prim:
                carb.log_warn("[SnapToObject] Failed to get or create prim at " + path)
                return
            r = max(float(radius), 1.0)
            if not sphere.GetRadiusAttr():
                sphere.CreateRadiusAttr(r)
            else:
                sphere.GetRadiusAttr().Set(r)
            xform = UsdGeom.Xformable(prim)
            translate_op = _get_translate_op(xform)
            if translate_op is None:
                translate_op = xform.AddTranslateOp(UsdGeom.XformOp.PrecisionDouble)
            translate_op.Set(Gf.Vec3d(world_pos[0], world_pos[1], world_pos[2]))
            if not sphere.GetDisplayColorAttr():
                sphere.CreateDisplayColorAttr()
            sphere.GetDisplayColorAttr().Set([Gf.Vec3f(color_rgb[0], color_rgb[1], color_rgb[2])])
            imageable = UsdGeom.Imageable(prim)
            imageable.MakeVisible()
            vis_attr = imageable.GetVisibilityAttr()
            if vis_attr:
                vis_attr.Set(UsdGeom.Tokens.inherited)
        viewport = get_active_viewport()
        if viewport is not None:
            try:
                frame_viewport_prims(viewport, prims=[path])
            except Exception as e:
                carb.log_warn(f"[SnapToObject] frame_viewport_prims: {e}")
    except Exception as e:
        carb.log_warn(f"[SnapToObject] _show_point_indicator failed: {e}")


def _show_source_point(stage, world_pos, radius=None):
    """Show indicator at the picked source point (green sphere). radius scales with scene if None."""
    if radius is None:
        radius = 0.5
    _show_point_indicator(stage, _SOURCE_POINT_PATH, world_pos, radius=radius, color_rgb=(0.2, 0.9, 0.2))


def _show_target_point(stage, world_pos, radius=None):
    """Show indicator at the picked target point (orange sphere)."""
    if radius is None:
        radius = 0.5
    _show_point_indicator(stage, _TARGET_POINT_PATH, world_pos, radius=radius, color_rgb=(1.0, 0.5, 0.0))


def _clear_point_indicator(stage, path):
    if stage is None:
        return
    try:
        prim = stage.GetPrimAtPath(path)
        if prim:
            session = stage.GetSessionLayer()
            with Usd.EditContext(stage, session):
                stage.RemovePrim(path)
    except Exception as e:
        carb.log_warn(f"[SnapToObject] _clear_point_indicator failed: {e}")


def _clear_pick_highlight(stage):
    """Remove all temporary pick highlight prims (legacy single + source + target)."""
    if stage is None:
        return
    for path in (_PICK_HIGHLIGHT_PATH, _SOURCE_POINT_PATH, _TARGET_POINT_PATH):
        _clear_point_indicator(stage, path)


def _viewport_local_to_pixel(local_x, local_y, width, height, viewport_api):
    """Convert viewport-local (local_x, local_y) and size to texture pixel. Returns (pixel_x, pixel_y)."""
    res = getattr(viewport_api, "resolution", None) if viewport_api else None
    if res is None or not isinstance(res, (list, tuple)) or len(res) < 2:
        return (int(local_x), int(local_y))
    res_w, res_h = int(res[0]), int(res[1])
    if res_w <= 0 or res_h <= 0:
        return (int(local_x), int(local_y))
    pixel_x = min(int(local_x * res_w / width), res_w - 1)
    pixel_y = min(int(local_y * res_h / height), res_h - 1)
    return (pixel_x, pixel_y)


def _mouse_to_viewport_pixel(mouse_x, mouse_y, viewport_window, viewport_api):
    """
    Convert carb mouse to viewport texture pixel (x, y). Returns (pixel_x, pixel_y) or None.
    """
    coords = _mouse_to_viewport_local(mouse_x, mouse_y, viewport_window)
    if coords is None:
        return None
    local_x, local_y, width, height = coords
    res = getattr(viewport_api, "resolution", None) if viewport_api else None
    if res is None or not isinstance(res, (list, tuple)) or len(res) < 2:
        return (int(local_x), int(local_y))
    res_w, res_h = int(res[0]), int(res[1])
    if res_w <= 0 or res_h <= 0:
        return (int(local_x), int(local_y))
    pixel_x = min(int(local_x * res_w / width), res_w - 1)
    pixel_y = min(int(local_y * res_h / height), res_h - 1)
    return (pixel_x, pixel_y)


def _viewport_pick_with_request_query_from_coords(viewport_api, local_x, local_y, width, height, on_hit_callback):
    """Use ViewportAPI.request_query(pixel, callback) when coords are already viewport-local."""
    if viewport_api is None or not hasattr(viewport_api, "request_query"):
        return False
    pixel = _viewport_local_to_pixel(local_x, local_y, width, height, viewport_api)
    def query_completed(*args):
        pos = None
        if len(args) >= 2:
            path_arg, pos = args[0], args[1]
            if pos is None and path_arg is not None and hasattr(path_arg, "__len__") and len(path_arg) >= 3:
                pos = path_arg
        elif len(args) == 1 and args[0] is not None and hasattr(args[0], "__len__"):
            pos = args[0]
        if pos is not None:
            try:
                hit_tuple = (float(pos[0]), float(pos[1]), float(pos[2]))
            except (TypeError, IndexError):
                hit_tuple = None
        else:
            hit_tuple = None
        app = omni.kit.app.get_app()
        if app:
            app.post_update_call(lambda: on_hit_callback(hit_tuple))
        else:
            on_hit_callback(hit_tuple)
    try:
        viewport_api.request_query(pixel, query_completed)
        return True
    except Exception:
        return False


def _viewport_pick_raycast_from_local(stage, local_x, local_y, width, height, on_hit_callback):
    """
    Build a ray from viewport camera through (local_x, local_y) in viewport space and raycast.
    """
    if not _RAYCAST_AVAILABLE or stage is None:
        if on_hit_callback:
            on_hit_callback(None)
        return
    try:
        camera_path = get_active_viewport_camera_string()
        if not camera_path:
            on_hit_callback(None)
            return
        camera_prim = stage.GetPrimAtPath(camera_path)
        if not camera_prim or not camera_prim.IsA(UsdGeom.Camera):
            on_hit_callback(None)
            return
        cam = UsdGeom.Camera(camera_prim)
        world = _get_world_transform(camera_prim)
        cam_pos = world.ExtractTranslation()
        if width <= 0 or height <= 0:
            on_hit_callback(None)
            return
        ndc_x = (2.0 * local_x / width) - 1.0
        ndc_y = 1.0 - (2.0 * local_y / height)
        proj = cam.ComputeProjectionMatrix()
        view = world.GetInverse()
        view_proj = proj * view
        inv_vp = view_proj.GetInverse()
        near_pt = inv_vp.Transform(Gf.Vec4d(ndc_x, ndc_y, -1, 1))
        far_pt = inv_vp.Transform(Gf.Vec4d(ndc_x, ndc_y, 1, 1))
        if abs(near_pt[3]) < 1e-9 or abs(far_pt[3]) < 1e-9:
            on_hit_callback(None)
            return
        near_pt = Gf.Vec3d(near_pt[0] / near_pt[3], near_pt[1] / near_pt[3], near_pt[2] / near_pt[3])
        far_pt = Gf.Vec3d(far_pt[0] / far_pt[3], far_pt[1] / far_pt[3], far_pt[2] / far_pt[3])
        direction = (far_pt - near_pt)
        len_d = (direction[0]**2 + direction[1]**2 + direction[2]**2) ** 0.5
        if len_d < 1e-9:
            on_hit_callback(None)
            return
        direction = (direction[0] / len_d, direction[1] / len_d, direction[2] / len_d)
        origin = (cam_pos[0], cam_pos[1], cam_pos[2])
        try:
            ray = raycast_query.Ray(origin, direction, 0.0, 1e7)
        except TypeError:
            ray = raycast_query.Ray(origin, direction)
        def on_hit(ray, result):
            if result.valid and hasattr(result, "hit_position"):
                pos = result.hit_position
                hit_tuple = (float(pos[0]), float(pos[1]), float(pos[2]))
            else:
                hit_tuple = None
            # Raycast callback may run on a worker thread; run UI update on main thread
            app = omni.kit.app.get_app()
            if app:
                app.post_update_call(lambda: on_hit_callback(hit_tuple))
            else:
                on_hit_callback(hit_tuple)
        ifr = raycast_query.acquire_raycast_query_interface()
        ifr.submit_raycast_query(ray, on_hit)
    except Exception:
        if on_hit_callback:
            on_hit_callback(None)


class SnapToObjectExtension(omni.ext.IExt):
    """Extension that snaps selected object(s) onto the last-selected (target) object."""

    def on_startup(self, _ext_id):
        self._source_index = 0
        self._target_index = 0
        self._picked_source = None
        self._picked_target = None
        self._pick_waiting = None
        self._pick_deferred = None  # (which, mouse_x, mouse_y, norm_x, norm_y) - run pick next frame
        self._pick_selection_before = set()
        self._mouse_sub = None
        self._mouse_was_down = False

        self._window = ui.Window("Snap to Object", width=420, height=420)
        with self._window.frame:
            with ui.VStack(spacing=6):
                ui.Label("Snap selection onto target", height=0)
                ui.Spacer(height=6)
                self._mode_indicator_label = ui.Label(
                    "Source: Pick on surface → target: Pick on surface",
                    word_wrap=True,
                    height=0,
                )
                ui.Spacer(height=4)
                ui.Label("Point on mesh to move:", height=0)
                with ui.HStack(spacing=4):
                    def set_source(i):
                        self._source_index = i
                        self._pick_source_btn.visible = (i == 0)
                        self._update_mode_indicator()
                    for i, label in enumerate(SOURCE_OPTIONS):
                        ui.Button(label, clicked_fn=lambda i=i: set_source(i))
                    self._pick_source_btn = ui.Button("Pick in viewport", clicked_fn=self._start_pick_source)
                    self._pick_source_btn.visible = (self._source_index == 0)
                ui.Spacer(height=6)
                ui.Label("Point on target mesh:", height=0)
                with ui.HStack(spacing=4):
                    def set_target(i):
                        self._target_index = i
                        self._pick_target_btn.visible = (i == 0)
                        self._update_mode_indicator()
                    for i, label in enumerate(TARGET_OPTIONS):
                        ui.Button(label, clicked_fn=lambda i=i: set_target(i))
                    self._pick_target_btn = ui.Button("Pick in viewport", clicked_fn=self._start_pick_target)
                    self._pick_target_btn.visible = (self._target_index == 0)
                ui.Spacer(height=8)
                self._status_label = ui.Label("Pick on surface + Pick in viewport to choose a point on a mesh.", height=0)
                ui.Button("Snap", clicked_fn=self._on_snap)

        self._subscribe_pick()
        self._update_mode_indicator()
        def show_window():
            if self._window:
                self._window.visible = True
                self._window.focus()
        self._menu_items = [MenuItemDescription(name="Snap to Object", onclick_fn=show_window)]
        add_menu_items(self._menu_items, "Window")

    def _start_pick_source(self):
        stage = omni.usd.get_context().get_stage()
        if stage:
            _clear_point_indicator(stage, _SOURCE_POINT_PATH)
        self._pick_waiting = "source"
        self._pick_selection_before = set(
            str(p) for p in omni.usd.get_context().get_selection().get_selected_prim_paths()
        )
        self._status_label.text = "Select mesh(es) to move + target (last = target). Click Pick to set source point."

    def _start_pick_target(self):
        stage = omni.usd.get_context().get_stage()
        if stage:
            _clear_point_indicator(stage, _TARGET_POINT_PATH)
        self._pick_waiting = "target"
        self._pick_selection_before = set(
            str(p) for p in omni.usd.get_context().get_selection().get_selected_prim_paths()
        )
        self._status_label.text = "Select mesh(es) + target (last = target). Click Pick to set target point."

    def _update_mode_indicator(self):
        """Update the label that shows the current source and target point options."""
        if not getattr(self, "_mode_indicator_label", None):
            return
        src = SOURCE_OPTIONS[min(self._source_index, len(SOURCE_OPTIONS) - 1)]
        tgt = TARGET_OPTIONS[min(self._target_index, len(TARGET_OPTIONS) - 1)]
        self._mode_indicator_label.text = f"Source: {src} → target: {tgt}"

    def _subscribe_pick(self):
        import omni.kit.app
        app = omni.kit.app.get_app()
        self._input_interface = carb.input.acquire_input_interface()
        self._keyboard = self._input_interface.get_keyboard()
        self._mouse_sub = app.get_update_event_stream().create_subscription_to_pop(self._on_update_pick)

    def _on_update_pick(self, event):
        # Selection-based pick: when waiting for pick, use current selection (first=source, last=target)
        if self._pick_waiting is not None:
            stage = omni.usd.get_context().get_stage()
            if stage:
                paths = list(omni.usd.get_context().get_selection().get_selected_prim_paths())
                if len(paths) >= 1:
                    which = self._pick_waiting
                    prim_path = paths[0] if which == "source" else paths[-1]
                    pos, radius = _get_prim_bbox_center_and_radius(stage, prim_path)
                    carb.log_info(f"[SnapToObject] Pick: which={which}, prim={prim_path}, pos={pos}, radius={radius}")
                    if pos is not None:
                        self._pick_waiting = None
                        if which == "source":
                            self._picked_source = tuple(pos)
                            self._status_label.text = "Source set. Green sphere in viewport (or see Outliner: /World/SnapToObjectIndicators)."
                            _show_source_point(stage, pos, radius=radius)
                        else:
                            self._picked_target = tuple(pos)
                            self._status_label.text = "Target set. Orange sphere in viewport (or see Outliner: /World/SnapToObjectIndicators)."
                            _show_target_point(stage, pos, radius=radius)
                        return
                elif len(paths) == 0:
                    self._status_label.text = "Select at least one mesh in the viewport, then the point will be set."
        # Run deferred pick from previous frame (so viewport/raycast see consistent state)
        if self._pick_deferred is not None:
            which, mouse_x, mouse_y, norm_x, norm_y = self._pick_deferred
            self._pick_deferred = None
            stage = omni.usd.get_context().get_stage()
            viewport = get_active_viewport()
            viewport_window = get_active_viewport_window()
            viewport_api = _get_viewport_api_from_window(viewport_window) or viewport
            coords = _mouse_to_viewport_local(mouse_x, mouse_y, viewport_window, norm_x, norm_y)
            if coords is None and norm_x is not None and norm_y is not None and viewport_window is not None:
                coords = _normalized_to_viewport_local(norm_x, norm_y, viewport_window)
            if coords is None and viewport_window is not None:
                w = getattr(viewport_window, "width", None) or 1024
                h = getattr(viewport_window, "height", None) or 768
                if w > 0 and h > 0:
                    coords = (w * 0.5, h * 0.5, w, h)
            selection_before = getattr(self, "_pick_selection_before", None) or set()
            def cb(pos):
                if pos is None:
                    fallback = _get_selection_bbox_center(stage)
                    if fallback is not None:
                        sel_now = set(str(p) for p in omni.usd.get_context().get_selection().get_selected_prim_paths())
                        if len(sel_now) == 1 and (sel_now != selection_before or len(selection_before) != 1):
                            pos = fallback
                if which == "source":
                    self._picked_source = tuple(pos) if pos else None
                    self._status_label.text = "Source point picked." if pos else "Pick failed. Select the mesh then click Pick in viewport again."
                    if pos:
                        _show_source_point(stage, pos)
                    else:
                        _clear_point_indicator(stage, _SOURCE_POINT_PATH)
                else:
                    self._picked_target = tuple(pos) if pos else None
                    self._status_label.text = "Target point picked." if pos else "Pick failed. Select the mesh then click Pick in viewport again."
                    if pos:
                        _show_target_point(stage, pos)
                    else:
                        _clear_point_indicator(stage, _TARGET_POINT_PATH)
            if coords is None:
                cb(None)
                return
            local_x, local_y, width, height = coords
            if _viewport_pick_with_request_query_from_coords(viewport_api, local_x, local_y, width, height, cb):
                return
            _viewport_pick_raycast_from_local(stage, local_x, local_y, width, height, cb)
            return
        if self._pick_waiting is None:
            self._mouse_was_down = self._input_interface.get_mouse_btn_pressed(carb.input.MouseButton.LEFT)
            return
        mouse_down = self._input_interface.get_mouse_btn_pressed(carb.input.MouseButton.LEFT)
        if not mouse_down or self._mouse_was_down:
            self._mouse_was_down = mouse_down
            return
        self._mouse_was_down = True
        which = self._pick_waiting
        self._pick_waiting = None
        mouse_x = self._input_interface.get_mouse_pos_x()
        mouse_y = self._input_interface.get_mouse_pos_y()
        norm_x, norm_y = None, None
        try:
            app_window = omni.appwindow.get_default_app_window()
            if app_window:
                mouse = app_window.get_mouse()
                if mouse is not None and hasattr(self._input_interface, "get_mouse_coords_normalized"):
                    n = self._input_interface.get_mouse_coords_normalized(mouse)
                    if n is not None and len(n) >= 2:
                        norm_x, norm_y = float(n[0]), float(n[1])
                if norm_x is None and hasattr(self._input_interface, "get_mouse_coords_pixel"):
                    if mouse is not None:
                        p = self._input_interface.get_mouse_coords_pixel(mouse)
                        if p is not None and len(p) >= 2:
                            mouse_x, mouse_y = p[0], p[1]
        except Exception:
            pass
        self._pick_deferred = (which, mouse_x, mouse_y, norm_x, norm_y)
        self._status_label.text = "Picking..."

    def _on_snap(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            self._status_label.text = "No stage open."
            return
        sel = ctx.get_selection()
        paths = [str(p) for p in sel.get_selected_prim_paths()]
        if len(paths) < 2:
            self._status_label.text = "Select at least 2 meshes (last selected = target)."
            return
        target_path = paths[-1]
        to_move_paths = [p for p in paths[:-1] if stage.GetPrimAtPath(p) and stage.GetPrimAtPath(p).IsA(UsdGeom.Xformable)]
        if not to_move_paths:
            self._status_label.text = "No movable meshes in selection."
            return
        target_prim = stage.GetPrimAtPath(target_path)
        if not target_prim or not target_prim.IsA(UsdGeom.Xformable):
            self._status_label.text = "Target must be xformable."
            return

        time = Usd.TimeCode.Default()
        bbox_cache = UsdGeom.BBoxCache(time, includedPurposes=[UsdGeom.Tokens.default_])

        src_idx = min(max(self._source_index, 0), len(SOURCE_OPTIONS) - 1)
        tgt_idx = min(max(self._target_index, 0), len(TARGET_OPTIONS) - 1)
        source_mode = _source_mode_from_index(src_idx)
        target_mode = _target_mode_from_index(tgt_idx)
        ps = self._picked_source if source_mode == "Source: Pick on surface" else None
        pt = self._picked_target if target_mode == "Target: Pick on surface" else None
        delta = _snap_point_to_point(stage, to_move_paths, target_path, bbox_cache, source_mode, target_mode, ps, pt)

        if delta is None:
            if source_mode == "Source: Pick on surface" and not self._picked_source:
                self._status_label.text = "Pick a source point: click 'Pick in viewport' then click on the mesh."
            elif target_mode == "Target: Pick on surface" and not self._picked_target:
                self._status_label.text = "Pick a target point: click 'Pick in viewport' then click on the target mesh."
            else:
                self._status_label.text = "Could not compute snap. Check source/target point options."
            return
        count = 0
        for prim_path in to_move_paths:
            prim = stage.GetPrimAtPath(prim_path)
            world = _get_world_transform(prim)
            new_pos = world.ExtractTranslation() + delta
            _set_prim_world_translation(stage, prim, new_pos)
            count += 1
        self._status_label.text = f"Snapped {count} mesh(es)."

    def on_shutdown(self):
        if getattr(self, "_mouse_sub", None):
            self._mouse_sub.unsubscribe()
        self._mouse_sub = None
        try:
            stage = omni.usd.get_context().get_stage()
            _clear_pick_highlight(stage)
        except Exception:
            pass
        if getattr(self, "_menu_items", None):
            remove_menu_items(self._menu_items, "Window")
        self._menu_items = None
        self._window = None
        self._status_label = None
