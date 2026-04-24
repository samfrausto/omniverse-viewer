# Random Mesh Texture [my_company.random_mesh_texture]

Apply **random textures** or **random materials** to mesh prims in the current USD stage.

## Usage

1. Open a stage that contains mesh prims.
2. Open **Window → Utilities → Random Mesh Texture**.
3. Choose **Selected meshes only** (checked) or leave unchecked for all meshes.
4. Click **Apply random texture**.

## Image textures

- Place image files (`.png`, `.jpg`, `.jpeg`, `.tga`, `.bmp`) in the extension’s **data/textures** folder (e.g. `source/extensions/my_company.random_mesh_texture/data/textures/`).
- The tool picks a **random image** from that folder for each mesh and creates a **UsdPreviewSurface** material with a **UsdUVTexture** on `diffuseColor`, then binds it to the mesh.

## Fallback (no textures)

- If **data/textures** is missing or empty, the tool creates **UsdPreviewSurface** materials with a **random diffuse color** (no image) and binds them to the meshes, so you still get varied materials.

## Where to find it

**Window → Utilities → Random Mesh Texture**
