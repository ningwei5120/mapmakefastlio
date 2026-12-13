# agt_lidar_mask

Angle/range occluder mask for Livox MID-360 frames. The node removes points
inside a configurable azimuth/elevation/range window in one C++ pass and
republishes the frame on `/livox/lidar_masked`, so the LIO frontend consumes a
clean stream without paying a Python per-point cost. The raw recording keeps
the unfiltered stream, so datasets stay replayable and auditable.

## Window parameters

| parameter | unit | meaning |
|---|---|---|
| `mask_azimuth_min_deg` / `mask_azimuth_max_deg` | deg | horizontal window; `min > max` wraps across ±180° |
| `mask_elevation_min_deg` / `mask_elevation_max_deg` | deg | vertical window |
| `mask_range_min_m` / `mask_range_max_m` | m | distance window |

The mask window is published as a semi-transparent wedge on
`/livox/mask_markers` (RViz layout `mapping_v0.rviz` already contains the
`Lidar Occluder Mask` display).

## CLI

```bash
./scripts/run_mid360_mapping.sh <bag> <output> --no-rviz \
  --lidar-mask "160,-160,-30,10,0,2.5"

./scripts/run_mid360_live_mapping.sh <output> --no-rviz \
  --lidar-mask "160,-160,-30,10,0,2.5"
```

Format: `az_min,az_max,el_min,el_max,r_min,r_max` (degrees, metres). Empty
disables the mask. The launch remaps the LIO lidar input to
`/livox/lidar_masked`; the adapter/exporter/recorder and the raw bag still use
the original topic.

## Notes

- Filtering is a single in-place compaction per frame (O(n), no allocations
  after the initial copy), so it does not measurably slow mapping.
- Only the LIO input is filtered. PGO consumes the frontend cloud, which is
  already mask-free.
- The wedge marker is visualisation only; markers never enter the mapping data.
