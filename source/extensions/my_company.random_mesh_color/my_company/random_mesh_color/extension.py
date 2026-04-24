# SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: LicenseRef-NvidiaProprietary

"""
Random Mesh Color extension.

Applies random display colors to mesh prims in the USD stage—
either to selected meshes or to all meshes in the scene.
"""

import random
import omni.ext
import omni.ui as ui
import omni.usd
from omni.kit.menu.utils import MenuItemDescription, add_menu_items, remove_menu_items
from pxr import UsdGeom


def _get_mesh_prim_paths(stage, selected_only: bool):
    """Return list of prim paths that are meshes. If selected_only, filter by current selection."""
    if stage is None:
        return []
    if selected_only:
        sel = omni.usd.get_context().get_selection()
        paths = sel.get_selected_prim_paths()
        return [
            str(p) for p in paths
            if stage.GetPrimAtPath(p) and UsdGeom.Mesh(stage.GetPrimAtPath(p))
        ]
    # All meshes: traverse stage
    result = []
    for prim in stage.Traverse():
        if prim.IsA(UsdGeom.Mesh):
            result.append(str(prim.GetPath()))
    return result


def _apply_random_color_to_mesh(stage, prim_path: str, min_brightness: float = 0.35) -> bool:
    """Set displayColor on the mesh prim at prim_path to a random RGB. Returns True if applied."""
    prim = stage.GetPrimAtPath(prim_path)
    if not prim or not prim.IsA(UsdGeom.Mesh):
        return False
    gprim = UsdGeom.Gprim(prim)
    # Random color with minimum brightness so it stays visible
    r = min_brightness + (1.0 - min_brightness) * random.random()
    g = min_brightness + (1.0 - min_brightness) * random.random()
    b = min_brightness + (1.0 - min_brightness) * random.random()
    color_attr = gprim.CreateDisplayColorAttr()
    color_attr.Set([(r, g, b)])
    return True


class RandomMeshColorExtension(omni.ext.IExt):
    """Extension that applies random display colors to mesh prims."""

    def on_startup(self, _ext_id):
        self._apply_to_selection = True  # True = selection only, False = all meshes
        self._window = ui.Window("Random Mesh Color", width=320, height=180)
        with self._window.frame:
            with ui.VStack(spacing=8):
                ui.Label("Apply random colors to meshes", height=0)
                ui.Spacer(height=4)
                # Option: selection vs all
                self._scope_model = ui.SimpleBoolModel(self._apply_to_selection)
                with ui.HStack():
                    ui.Label("Scope:", width=80)
                    self._scope_checkbox = ui.CheckBox(self._scope_model)
                    ui.Label("Selected meshes only", width=0)
                ui.Spacer(height=4)
                self._status_label = ui.Label("Click Apply to set random display colors.", height=0)
                with ui.HStack():
                    ui.Button("Apply random colors", clicked_fn=self._on_apply)
        # Window menu
        def show_window():
            if self._window:
                self._window.visible = True
                self._window.focus()
        self._menu_items = [
            MenuItemDescription(name="Random Mesh Color", onclick_fn=show_window),
        ]
        add_menu_items(self._menu_items, "Window")

    def _on_apply(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            self._status_label.text = "No stage open."
            return
        selected_only = bool(self._scope_model.get_value_as_bool())
        paths = _get_mesh_prim_paths(stage, selected_only)
        if not paths:
            self._status_label.text = "No meshes found. Select meshes or use All meshes."
            return
        count = 0
        for p in paths:
            if _apply_random_color_to_mesh(stage, p):
                count += 1
        self._status_label.text = f"Applied random color to {count} mesh(es)."

    def on_shutdown(self):
        if getattr(self, "_menu_items", None):
            remove_menu_items(self._menu_items, "Window")
        self._menu_items = None
        self._window = None
        self._scope_model = None
        self._scope_checkbox = None
        self._status_label = None
