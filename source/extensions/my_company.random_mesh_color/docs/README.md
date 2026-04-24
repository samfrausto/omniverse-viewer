# Random Mesh Color [my_company.random_mesh_color]

Apply random **display colors** to mesh prims in the current USD stage.

## Usage

1. Open a stage that contains mesh prims.
2. Open **Window → Utilities → Random Mesh Color**.
3. **Selected meshes only** (checked): only selected prims that are meshes get a random color.
   **Unchecked**: every mesh in the stage gets a random color.
4. Click **Apply random colors**.

Colors are written to each mesh’s `displayColor` attribute (UsdGeom.Gprim) and are visible in the viewport when no stronger material is bound.
