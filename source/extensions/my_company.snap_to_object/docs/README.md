# Snap to Object [my_company.snap_to_object]

Snap selected mesh(es) onto a target mesh (last selected). Uses **point-to-point** snap: choose a point on the mesh to move and a point on the target; the selection is moved so those two points coincide.

## Point options

- **Mesh to move:** Pick on surface, BBox center, BBox bottom, BBox top  
- **Target mesh:** Pick on surface, Closest on surface, BBox center, BBox top  

## Pick on surface / Pick in viewport

1. Set **Point on mesh to move** (or **Point on target mesh**) to **Pick on surface**.
2. Click **Pick in viewport**.
3. With at least one mesh selected in the viewport, the point is set from that prim’s bbox center (first selected = source, last = target when picking target).
4. Green (source) and orange (target) sphere indicators appear under `/World/SnapToObjectIndicators` in the Outliner.

You can combine **Pick on surface** with **Closest on surface** or **BBox center/top** for the other side.

## Usage

1. Select one or more **meshes to move**, then select the **target** last.
2. Open **Window → Snap to Object**.
3. Choose **Point on mesh to move** and **Point on target mesh** (or use **Pick on surface** + **Pick in viewport**).
4. Click **Snap**.

## Where to find it

**Window → Snap to Object**
