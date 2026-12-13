cmake_minimum_required(VERSION 3.8)
project(agt_lidar_mask)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(livox_ros_driver2 REQUIRED)

add_library(${PROJECT_NAME}_filter src/mask_filter.cpp)
target_include_directories(${PROJECT_NAME}_filter PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>)
ament_target_dependencies(${PROJECT_NAME}_filter livox_ros_driver2)

add_executable(lidar_mask_node src/lidar_mask_node.cpp)
target_link_libraries(lidar_mask_node ${PROJECT_NAME}_filter)
ament_target_dependencies(lidar_mask_node rclcpp std_msgs visualization_msgs livox_ros_driver2)

install(TARGETS ${PROJECT_NAME}_filter lidar_mask_node
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY include/ DESTINATION include)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_mask_filter test/test_mask_filter.cpp)
  target_link_libraries(test_mask_filter ${PROJECT_NAME}_filter)
  ament_target_dependencies(test_mask_filter livox_ros_driver2)
endif()

ament_export_include_directories(include)
ament_export_libraries(${PROJECT_NAME}_filter)
ament_export_dependencies(livox_ros_driver2)
ament_package()
