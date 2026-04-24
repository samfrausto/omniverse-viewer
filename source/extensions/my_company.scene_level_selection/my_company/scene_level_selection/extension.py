# SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: LicenseRef-NvidiaProprietary
#
# NVIDIA CORPORATION, its affiliates and licensors retain all intellectual
# property and proprietary rights in and to this material, related
# documentation and any modifications thereto. Any use, reproduction,
# disclosure or distribution of this material and related documentation
# without an express license agreement from NVIDIA CORPORATION or
# its affiliates is strictly prohibited.

"""
Scene Level Selection extension.

Provides a UI with a slider to select all objects in the current USD stage
by hierarchy level (depth). Level 0 = root only, higher levels include more
descendants; "All" selects every prim in the stage.
"""

import omni.ext
import omni.ui as ui
import omni.usd
from omni.kit.menu.utils import MenuItemDescription, add_menu_items, remove_menu_items


def get_prim_paths_up_to_level(stage, max_depth: int):
    """
    Collect prim paths from the stage up to a given hierarchy depth.
    Root "/" is depth 0; its direct children are depth 1, etc.
    If max_depth < 0, no limit (select all).
    """
    if stage is None:
        return []

    paths = []
    root = stage.GetPseudoRoot()

    def visit(prim, depth):
        path = str(prim.GetPath())
        if path != "/":
            paths.append(path)
        if max_depth >= 0 and depth >= max_depth:
            return
        for child in prim.GetChildren():
            visit(child, depth + 1)

    visit(root, 0)
    return paths


class SceneLevelSelectionExtension(omni.ext.IExt):
    """Extension that adds a window with a slider to select scene prims by hierarchy level."""

    # Slider range: 0 = root only, 1..N = that depth, MAX = "All"
    MIN_LEVEL = 0
    MAX_LEVEL = 20
    ALL_LEVELS = MAX_LEVEL  # Use max slider value as "all levels"

    def on_startup(self, _ext_id):
        self._path_count = 0
        self._level_model = ui.SimpleIntModel(
            1,
            min=SceneLevelSelectionExtension.MIN_LEVEL,
            max=SceneLevelSelectionExtension.MAX_LEVEL,
        )
        self._level_model.add_value_changed_fn(self._on_slider_changed)

        self._window = ui.Window("Scene Level Selection", width=320, height=200)
        with self._window.frame:
            with ui.VStack(spacing=8):
                ui.Label("Select objects by hierarchy level", height=0)
                ui.Spacer(height=4)

                # Level label
                self._level_label = ui.Label("Level: 1", height=0)
                self._count_label = ui.Label("Prims: 0", height=0)

                # Slider: 0 = root only, 1..19 = that depth, 20 = All
                self._slider = ui.IntSlider(
                    self._level_model,
                    min=SceneLevelSelectionExtension.MIN_LEVEL,
                    max=SceneLevelSelectionExtension.MAX_LEVEL,
                )

                ui.Spacer(height=4)
                with ui.HStack():
                    ui.Button("Select by level", clicked_fn=self._apply_selection)
                    ui.Button("Clear selection", clicked_fn=self._clear_selection)

        self._update_labels()

        # Add "Scene Level Selection" to the Window menu so the tool is easy to find
        def show_window():
            if self._window:
                self._window.visible = True
                self._window.focus()

        self._menu_items = [
            MenuItemDescription(
                name="Scene Level Selection",
                onclick_fn=show_window,
            )
        ]
        add_menu_items(self._menu_items, "Window")

    def _on_slider_changed(self, *args):
        self._update_labels()

    def _get_level(self):
        return int(self._level_model.get_value_as_int())

    def _update_labels(self):
        level = self._get_level()
        if level == SceneLevelSelectionExtension.ALL_LEVELS:
            self._level_label.text = "Level: All"
        else:
            self._level_label.text = f"Level: {level}"
        self._path_count = self._get_current_count()
        self._count_label.text = f"Prims: {self._path_count}"

    def _get_current_count(self):
        """Number of prims that would be selected at current level (for display)."""
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return 0
        level = self._get_level()
        max_d = -1 if level == SceneLevelSelectionExtension.ALL_LEVELS else level
        return len(get_prim_paths_up_to_level(stage, max_d))

    def _apply_selection(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return
        level = self._get_level()
        max_d = -1 if level == SceneLevelSelectionExtension.ALL_LEVELS else level
        paths = get_prim_paths_up_to_level(stage, max_d)
        sel = ctx.get_selection()
        sel.clear_selected_prim_paths()
        if paths:
            sel.set_selected_prim_paths(paths, True)
        self._update_labels()

    def _clear_selection(self):
        omni.usd.get_context().get_selection().clear_selected_prim_paths()
        self._update_labels()

    def on_shutdown(self):
        if getattr(self, "_menu_items", None):
            remove_menu_items(self._menu_items, "Window")
        self._menu_items = None
        self._window = None
        self._slider = None
        self._level_model = None
        self._level_label = None
        self._count_label = None
