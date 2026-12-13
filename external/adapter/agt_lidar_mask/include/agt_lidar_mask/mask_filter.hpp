#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

#include "livox_ros_driver2/msg/custom_point.hpp"

namespace agt_lidar_mask
{

struct MaskConfig
{
  // Horizontal (azimuth) window in degrees, [min, max] inclusive, wrapped to
  // (-180, 180]. A window crossing +-180 is supported (min > max).
  double azimuth_min_deg{-180.0};
  double azimuth_max_deg{180.0};
  // Vertical (elevation) window in degrees.
  double elevation_min_deg{-90.0};
  double elevation_max_deg{90.0};
  // Range window in metres.
  double range_min_m{0.0};
  double range_max_m{1e9};

  bool enabled() const
  {
    return !(azimuth_min_deg == -180.0 && azimuth_max_deg == 180.0 &&
             elevation_min_deg == -90.0 && elevation_max_deg == 90.0 &&
             range_min_m == 0.0 && range_max_m >= 1e8);
  }
};

inline double wrapDegrees(double value)
{
  value = std::fmod(value + 180.0, 360.0);
  if (value < 0.0) {
    value += 360.0;
  }
  return value - 180.0;
}

inline bool insideMask(double x, double y, double z, const MaskConfig & mask)
{
  const double range = std::sqrt(x * x + y * y + z * z);
  if (range < mask.range_min_m || range > mask.range_max_m) {
    return false;
  }
  const double azimuth = wrapDegrees(std::atan2(y, x) * 57.29577951308232);
  const double elevation = std::atan2(z, std::sqrt(x * x + y * y)) * 57.29577951308232;
  if (elevation < mask.elevation_min_deg || elevation > mask.elevation_max_deg) {
    return false;
  }
  if (mask.azimuth_min_deg <= mask.azimuth_max_deg) {
    return azimuth >= mask.azimuth_min_deg && azimuth <= mask.azimuth_max_deg;
  }
  return azimuth >= mask.azimuth_min_deg || azimuth <= mask.azimuth_max_deg;
}

// Single pass over the frame: keep points outside the mask, preserve order and
// every other field. No dynamic allocation per point beyond one reserve.
std::vector<livox_ros_driver2::msg::CustomPoint> applyMask(
  const std::vector<livox_ros_driver2::msg::CustomPoint> & input, const MaskConfig & mask,
  std::size_t * removed = nullptr);

// In-place variant used on the hot path: compacts the vector without copying
// and returns the number of kept points.
std::size_t applyMaskInPlace(std::vector<livox_ros_driver2::msg::CustomPoint> & points,
  const MaskConfig & mask, std::size_t * removed = nullptr);

}  // namespace agt_lidar_mask
