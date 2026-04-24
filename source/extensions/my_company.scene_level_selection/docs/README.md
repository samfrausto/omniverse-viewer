# Scene Level Selection [my_company.scene_level_selection]

Select all objects in the current USD stage by hierarchy level using a UI slider.

## Features

- **Level slider**: Choose how deep in the hierarchy to select (0 = root only, 1–19 = that depth, 20 = All).
- **Select by level**: Applies the current level and selects all prims up to that depth.
- **Clear selection**: Clears the current selection.
- **Prim count**: Shows how many prims will be selected at the current level.

## Usage

1. Open a stage in your Omniverse app (e.g. My USC Composer).
2. Open the tool: **Window → Utilities → Scene Level Selection**.
3. Move the slider to the desired level (or **All** for the whole stage).
4. Click **Select by level** to select all prims up to that level.

## Adding to your app

Add this extension to your application’s `.kit` file:

```toml
[dependencies]
"my_company.scene_level_selection" = {}
```

Then ensure the extension is built/linked from `extensions/scene_level_selection` (e.g. by including it in your premake/app config or copying it into `source/extensions/` and building).
