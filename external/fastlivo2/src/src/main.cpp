#include "LIVMapper.h"
#include <iostream>

int main(int argc, char **argv)
{
  int exit_code = 0;
  try {
    rclcpp::init(argc, argv);
    rclcpp::NodeOptions options;
    options.allow_undeclared_parameters(true);
    options.automatically_declare_parameters_from_overrides(true);
    auto bootstrap_node = std::make_shared<rclcpp::Node>("fastlivo_bootstrap");
    rclcpp::Node::SharedPtr nh = bootstrap_node;
    image_transport::ImageTransport it_(bootstrap_node);
    LIVMapper mapper(nh, "laserMapping", options);
    mapper.initializeSubscribersAndPublishers(nh, it_);
    mapper.run(nh);
  } catch (const rclcpp::exceptions::RCLError &e) {
    std::cerr << "FAST-LIVO2 RCLError during shutdown/run: " << e.what() << std::endl;
    exit_code = rclcpp::ok() ? 1 : 0;
  } catch (const std::exception &e) {
    std::cerr << "FAST-LIVO2 exception: " << e.what() << std::endl;
    exit_code = 1;
  }

  if (rclcpp::ok()) {
    rclcpp::shutdown();
  }
  return exit_code;
}
