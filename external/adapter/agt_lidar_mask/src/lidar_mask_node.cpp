#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

#include "agt_lidar_mask/mask_filter.hpp"
#include "livox_ros_driver2/msg/custom_msg.hpp"
#include "rclcpp/rclcpp.hpp"
#include "visualization_msgs/msg/marker.hpp"
#include "visualization_msgs/msg/marker_array.hpp"

namespace agt_lidar_mask
{

class LidarMaskNode : public rclcpp::Node
{
public:
  LidarMaskNode() : Node("lidar_mask_node")
  {
    input_topic_ = declare_parameter<std::string>("input_topic", "/livox/lidar");
    output_topic_ = declare_parameter<std::string>("output_topic", "/livox/lidar_masked");
    mask_.azimuth_min_deg = declare_parameter<double>("mask_azimuth_min_deg", -180.0);
    mask_.azimuth_max_deg = declare_parameter<double>("mask_azimuth_max_deg", 180.0);
    mask_.elevation_min_deg = declare_parameter<double>("mask_elevation_min_deg", -90.0);
    mask_.elevation_max_deg = declare_parameter<double>("mask_elevation_max_deg", 90.0);
    mask_.range_min_m = declare_parameter<double>("mask_range_min_m", 0.0);
    mask_.range_max_m = declare_parameter<double>("mask_range_max_m", 1e9);
    if (!mask_.enabled()) {
      throw std::runtime_error(
        "mask window covers the whole sphere; do not start the node with an empty mask");
    }
    auto qos = rclcpp::SensorDataQoS();
    publisher_ = create_publisher<livox_ros_driver2::msg::CustomMsg>(output_topic_, qos);
    markers_ = create_publisher<visualization_msgs::msg::MarkerArray>("/livox/mask_markers", 10);
    subscription_ = create_subscription<livox_ros_driver2::msg::CustomMsg>(
      input_topic_, qos, [this](livox_ros_driver2::msg::CustomMsg::ConstSharedPtr message) {
        onCloud(*message);
      });
    marker_timer_ = create_wall_timer(std::chrono::seconds(1), [this]() { publishMarkers(); });
    RCLCPP_INFO(get_logger(),
      "lidar mask active: azimuth [%.1f, %.1f] deg, elevation [%.1f, %.1f] deg, "
      "range [%.2f, %.2f] m; %s -> %s", mask_.azimuth_min_deg, mask_.azimuth_max_deg,
      mask_.elevation_min_deg, mask_.elevation_max_deg, mask_.range_min_m, mask_.range_max_m,
      input_topic_.c_str(), output_topic_.c_str());
  }

private:
  void onCloud(const livox_ros_driver2::msg::CustomMsg & message)
  {
    if (message.header.frame_id.empty() == false) {
      frame_id_ = message.header.frame_id;
    }
    // std::vector<CustomPoint> holds every point inline, so the copy below is
    // one contiguous allocation instead of per-point object churn.
    std::vector<livox_ros_driver2::msg::CustomPoint> points(message.points.begin(), message.points.end());
    std::size_t removed = 0;
    auto kept = applyMaskInPlace(points, mask_, &removed);
    livox_ros_driver2::msg::CustomMsg output;
    output.header = message.header;
    output.timebase = message.timebase;
    output.lidar_id = message.lidar_id;
    output.rsvd = message.rsvd;
    output.point_num = static_cast<uint32_t>(kept);
    output.points = std::move(points);
    output.points.resize(kept);
    publisher_->publish(output);
    removed_points_ += removed;
    ++frames_;
    if (frames_ % 100 == 0) {
      RCLCPP_INFO(get_logger(), "mask: %zu frames, %zu occluder points removed", frames_,
        removed_points_);
    }
  }

  void publishMarkers()
  {
    visualization_msgs::msg::MarkerArray array;
    visualization_msgs::msg::Marker wedge;
    wedge.header.frame_id = frame_id_.empty() ? "livox_frame" : frame_id_;
    wedge.header.stamp = now();
    wedge.ns = "lidar_mask";
    wedge.id = 0;
    wedge.type = visualization_msgs::msg::Marker::TRIANGLE_LIST;
    wedge.action = visualization_msgs::msg::Marker::ADD;
    wedge.pose.orientation.w = 1.0;
    wedge.scale.x = wedge.scale.y = wedge.scale.z = 1.0;
    wedge.color.r = 1.0f;
    wedge.color.g = 0.35f;
    wedge.color.b = 0.2f;
    wedge.color.a = 0.35f;
    const double radius = std::min(mask_.range_max_m, 30.0);
    double start = mask_.azimuth_min_deg;
    double end = mask_.azimuth_max_deg;
    if (start > end) {
      end += 360.0;
    }
    const double z = mask_.elevation_max_deg > 20.0
      ? std::tan(20.0 * 3.141592653589793 / 180.0) * radius : 0.0;
    constexpr int kSteps = 12;
    for (int i = 0; i < kSteps; ++i) {
      const double a0 = (start + (end - start) * i / kSteps) * 3.141592653589793 / 180.0;
      const double a1 = (start + (end - start) * (i + 1) / kSteps) * 3.141592653589793 / 180.0;
      geometry_msgs::msg::Point origin;
      geometry_msgs::msg::Point p0;
      geometry_msgs::msg::Point p1;
      p0.x = radius * std::cos(a0);
      p0.y = radius * std::sin(a0);
      p0.z = z;
      p1.x = radius * std::cos(a1);
      p1.y = radius * std::sin(a1);
      p1.z = z;
      wedge.points.push_back(origin);
      wedge.points.push_back(p0);
      wedge.points.push_back(p1);
    }
    array.markers.push_back(wedge);
    markers_->publish(array);
  }

  std::string input_topic_;
  std::string output_topic_;
  std::string frame_id_;
  MaskConfig mask_;
  rclcpp::Publisher<livox_ros_driver2::msg::CustomMsg>::SharedPtr publisher_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr markers_;
  rclcpp::Subscription<livox_ros_driver2::msg::CustomMsg>::SharedPtr subscription_;
  rclcpp::TimerBase::SharedPtr marker_timer_;
  std::size_t frames_{0};
  std::size_t removed_points_{0};
};

}  // namespace agt_lidar_mask

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<agt_lidar_mask::LidarMaskNode>());
  rclcpp::shutdown();
  return 0;
}
