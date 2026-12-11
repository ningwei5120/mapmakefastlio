cmake_minimum_required(VERSION 3.8)
project(agt_map_frontend_api)

find_package(ament_cmake REQUIRED)

# 与源契约一致：仅声明稳定话题常量，不引入 ROSIDL 类型。
install(DIRECTORY include/ DESTINATION include)
ament_export_include_directories(include)
ament_package()
