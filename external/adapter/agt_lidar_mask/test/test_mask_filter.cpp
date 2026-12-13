#include <gtest/gtest.h>

#include <cmath>
#include <vector>

#include "agt_lidar_mask/mask_filter.hpp"

using agt_lidar_mask::MaskConfig;
using agt_lidar_mask::applyMask;
using agt_lidar_mask::applyMaskInPlace;
using agt_lidar_mask::insideMask;
using agt_lidar_mask::wrapDegrees;
using livox_ros_driver2::msg::CustomPoint;

namespace
{
CustomPoint point(double x, double y, double z)
{
  CustomPoint value;
  value.x = static_cast<float>(x);
  value.y = static_cast<float>(y);
  value.z = static_cast<float>(z);
  value.reflectivity = 1;
  value.offset_time = 0;
  return value;
}

MaskConfig rearWindow()
{
  MaskConfig mask;
  // Rear blind spot around +-180 deg: the window crosses the wrap seam.
  mask.azimuth_min_deg = 160.0;
  mask.azimuth_max_deg = -160.0;
  mask.elevation_min_deg = -30.0;
  mask.elevation_max_deg = 10.0;
  mask.range_min_m = 0.0;
  mask.range_max_m = 3.0;
  return mask;
}
}  // namespace

TEST(MaskFilter, WrapsAzimuthAcrossPlusMinus180)
{
  EXPECT_NEAR(-170.0, wrapDegrees(190.0), 1e-9);
  EXPECT_NEAR(-170.0, wrapDegrees(190.0 + 360.0), 1e-9);
  EXPECT_NEAR(170.0, wrapDegrees(170.0), 1e-9);
  EXPECT_NEAR(0.0, wrapDegrees(360.0), 1e-9);
}

TEST(MaskFilter, KeepsFrontPointsAndDropsRearOccluder)
{
  const auto mask = rearWindow();
  // Occluder behind the vehicle, inside the whole window.
  EXPECT_TRUE(insideMask(-2.0, 0.0, -0.2, mask));
  EXPECT_TRUE(insideMask(-2.0, 0.5, 0.0, mask));
  // Beyond the range gate, outside the window.
  EXPECT_FALSE(insideMask(-5.0, 0.0, 0.0, mask));
  // Ahead of the vehicle, outside the azimuth window.
  EXPECT_FALSE(insideMask(2.0, 0.0, 0.0, mask));
  // Rear but outside the elevation window.
  EXPECT_FALSE(insideMask(-2.0, 0.0, -1.8, mask));
}

TEST(MaskFilter, ApplyMaskPreservesOrderAndFields)
{
  const auto mask = rearWindow();
  std::vector<CustomPoint> frame{point(2.0, 0.0, 0.0), point(-1.0, 0.0, 0.0),
    point(0.0, 3.0, 0.0), point(-2.5, 0.1, -0.1), point(-10.0, 0.0, 0.0)};
  frame[2].line = 7;
  frame[2].tag = 33;
  std::size_t removed = 0;
  const auto kept = applyMask(frame, mask, &removed);
  ASSERT_EQ(3U, kept.size());
  EXPECT_EQ(2U, removed);
  EXPECT_FLOAT_EQ(2.0f, kept[0].x);
  EXPECT_FLOAT_EQ(3.0f, kept[1].y);
  EXPECT_EQ(7U, kept[1].line);
  EXPECT_EQ(33U, kept[1].tag);
  EXPECT_FLOAT_EQ(-10.0f, kept[2].x);
}

TEST(MaskFilter, InPlaceMatchesCopyingVariant)
{
  const auto mask = rearWindow();
  std::vector<CustomPoint> frame{point(2.0, 0.0, 0.0), point(-1.0, 0.0, 0.0),
    point(-2.0, 0.4, 0.0), point(0.0, 0.0, 2.5)};
  auto copy = frame;
  std::size_t removed = 0;
  const std::size_t kept = applyMaskInPlace(frame, mask, &removed);
  const auto reference = applyMask(copy, mask);
  ASSERT_EQ(reference.size(), kept);
  ASSERT_EQ(2U, removed);
  ASSERT_EQ(2U, kept);
  for (std::size_t index = 0; index < kept; ++index) {
    EXPECT_FLOAT_EQ(reference[index].x, frame[index].x);
    EXPECT_FLOAT_EQ(reference[index].y, frame[index].y);
  }
}

TEST(MaskFilter, DisabledConfigReportsItself)
{
  MaskConfig mask;
  EXPECT_FALSE(mask.enabled());
  EXPECT_TRUE(rearWindow().enabled());
}
