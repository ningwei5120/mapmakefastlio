#include "agt_lidar_mask/mask_filter.hpp"

#include <cmath>

namespace agt_lidar_mask
{

std::vector<livox_ros_driver2::msg::CustomPoint> applyMask(
  const std::vector<livox_ros_driver2::msg::CustomPoint> & input, const MaskConfig & mask,
  std::size_t * removed)
{
  std::vector<livox_ros_driver2::msg::CustomPoint> output;
  output.reserve(input.size());
  std::size_t dropped = 0;
  for (const auto & point : input) {
    if (insideMask(point.x, point.y, point.z, mask)) {
      ++dropped;
      continue;
    }
    output.push_back(point);
  }
  if (removed != nullptr) {
    *removed = dropped;
  }
  return output;
}

std::size_t applyMaskInPlace(std::vector<livox_ros_driver2::msg::CustomPoint> & points,
  const MaskConfig & mask, std::size_t * removed)
{
  std::size_t write = 0;
  std::size_t dropped = 0;
  for (std::size_t read = 0; read < points.size(); ++read) {
    if (insideMask(points[read].x, points[read].y, points[read].z, mask)) {
      ++dropped;
      continue;
    }
    if (write != read) {
      points[write] = points[read];
    }
    ++write;
  }
  if (removed != nullptr) {
    *removed = dropped;
  }
  return write;
}

}  // namespace agt_lidar_mask
