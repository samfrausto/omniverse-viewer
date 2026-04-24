# SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: LicenseRef-NvidiaProprietary

"""
Random Mesh Texture extension.

Applies random textures or random-color materials to mesh prims.
Uses image files from the extension's data/textures folder if present;
otherwise applies UsdPreviewSurface materials with random diffuse colors.
"""

import os
import random
import omni.ext
import omni.ui as ui
import omni.usd
from omni.kit.menu.utils import MenuItemDescription, add_menu_items, remove_menu_items
from pxr import Sdf, UsdGeom, UsdShade


LOOKS_SCOPE = "/World/Looks"
TEXTURE_SUBFOLDER = "textures"


def _get_extension_textures_folder(ext_id: str):
    """Return the data/textures folder path for this extension, or None."""
    try:
        app = omni.kit.app.get_app()
        ext_mgr = app.get_extension_manager()
        ext_path = ext_mgr.get_extension_path(ext_id)
        if ext_path:
            folder = os.path.join(ext_path, "data", TEXTURE_SUBFOLDER)
            if os.path.isdir(folder):
                return folder
    except Exception:
        pass
    return None


def _collect_texture_paths(folder: str):
    """Return list of absolute paths to image files in folder."""
    paths = []
    for name in os.listdir(folder):
        lower = name.lower()
        if lower.endswith((".png", ".jpg", ".jpeg", ".tga", ".bmp")):
            paths.append(os.path.join(folder, name))
    return paths


def _get_mesh_prim_paths(stage, selected_only: bool):
    """Return list of prim paths that are meshes."""
    if stage is None:
        return []
    if selected_only:
        sel = omni.usd.get_context().get_selection()
        paths = sel.get_selected_prim_paths()
        return [
            str(p) for p in paths
            if stage.GetPrimAtPath(p) and UsdGeom.Mesh(stage.GetPrimAtPath(p))
        ]
    return [
        str(prim.GetPath())
        for prim in stage.Traverse()
        if prim.IsA(UsdGeom.Mesh)
    ]


def _ensure_looks_scope(stage):
    """Ensure /World/Looks scope exists. Return the scope prim."""
    scope = stage.GetPrimAtPath(LOOKS_SCOPE)
    if not scope:
        world = stage.GetPrimAtPath("/World")
        if not world:
            world = stage.DefinePrim("/World", "Xform")
        scope = stage.DefinePrim(LOOKS_SCOPE, "Scope")
    return scope


def _create_material_with_texture(stage, material_path: Sdf.Path, texture_file_path: str):
    """Create a UsdShade.Material with UsdPreviewSurface and UsdUVTexture."""
    mtl = UsdShade.Material.Define(stage, material_path)
    shader_path = material_path.AppendPath("Shader")
    shader = UsdShade.Shader.Define(stage, shader_path)
    shader.CreateIdAttr("UsdPreviewSurface")

    # Texture shader
    tex_path = material_path.AppendPath("DiffuseTexture")
    tex = UsdShade.Shader.Define(stage, tex_path)
    tex.CreateIdAttr("UsdUVTexture")
    tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture_file_path))
    tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)

    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
        tex.ConnectableAPI(), "rgb"
    )
    mtl.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return mtl


def _create_material_with_color(stage, material_path: Sdf.Path, r: float, g: float, b: float):
    """Create a UsdShade.Material with UsdPreviewSurface and diffuse color."""
    mtl = UsdShade.Material.Define(stage, material_path)
    shader_path = material_path.AppendPath("Shader")
    shader = UsdShade.Shader.Define(stage, shader_path)
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set((r, g, b))
    mtl.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return mtl


def _bind_material_to_prim(stage, prim_path: str, material: UsdShade.Material) -> bool:
    """Bind the material to the mesh prim. Returns True on success."""
    prim = stage.GetPrimAtPath(prim_path)
    if not prim or not prim.IsA(UsdGeom.Mesh):
        return False
    binding_api = UsdShade.MaterialBindingAPI.Apply(prim)
    binding_api.Bind(material)
    return True


class RandomMeshTextureExtension(omni.ext.IExt):
    """Extension that applies random textures or materials to mesh prims."""

    def on_startup(self, ext_id):
        self._ext_id = ext_id
        self._scope_model = ui.SimpleBoolModel(True)  # True = selected only
        self._window = ui.Window("Random Mesh Texture", width=340, height=200)
        with self._window.frame:
            with ui.VStack(spacing=8):
                ui.Label("Apply random texture/material to meshes", height=0)
                ui.Spacer(height=4)
                with ui.HStack():
                    ui.Label("Scope:", width=80)
                    ui.CheckBox(self._scope_model)
                    ui.Label("Selected meshes only", width=0)
                ui.Spacer(height=4)
                self._status_label = ui.Label(
                    "Add images to extension data/textures for image textures.",
                    height=0,
                )
                ui.Button("Apply random texture", clicked_fn=self._on_apply)

        def show_window():
            if self._window:
                self._window.visible = True
                self._window.focus()

        self._menu_items = [
            MenuItemDescription(name="Random Mesh Texture", onclick_fn=show_window),
        ]
        add_menu_items(self._menu_items, "Window")

    def _on_apply(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            self._status_label.text = "No stage open."
            return

        texture_folder = _get_extension_textures_folder(self._ext_id)
        texture_paths = _collect_texture_paths(texture_folder) if texture_folder else []
        use_textures = len(texture_paths) > 0

        selected_only = bool(self._scope_model.get_value_as_bool())
        mesh_paths = _get_mesh_prim_paths(stage, selected_only)
        if not mesh_paths:
            self._status_label.text = "No meshes found. Select meshes or use All meshes."
            return

        _ensure_looks_scope(stage)
        count = 0
        min_bright = 0.35

        for i, prim_path in enumerate(mesh_paths):
            base_name = prim_path.replace("/", "_").strip("_") or "mesh"
            material_path = Sdf.Path(f"{LOOKS_SCOPE}/RandomTex_{base_name}_{i}_{random.randint(0, 999999)}")

            if use_textures:
                tex_path = random.choice(texture_paths)
                _create_material_with_texture(stage, material_path, tex_path)
            else:
                r = min_bright + (1.0 - min_bright) * random.random()
                g = min_bright + (1.0 - min_bright) * random.random()
                b = min_bright + (1.0 - min_bright) * random.random()
                _create_material_with_color(stage, material_path, r, g, b)

            if _bind_material_to_prim(stage, prim_path, UsdShade.Material(stage.GetPrimAtPath(material_path))):
                count += 1

        if use_textures:
            self._status_label.text = f"Applied random texture to {count} mesh(es)."
        else:
            self._status_label.text = f"Applied random material to {count} mesh(es). Add images to data/textures for textures."

    def on_shutdown(self):
        if getattr(self, "_menu_items", None):
            remove_menu_items(self._menu_items, "Window")
        self._menu_items = None
        self._window = None
        self._scope_model = None
        self._status_label = None
