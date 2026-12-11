#ifndef AGT_MAP_FRONTEND_API__FRONTEND_TOPICS_HPP_
#define AGT_MAP_FRONTEND_API__FRONTEND_TOPICS_HPP_

#include <string>

namespace agt_map_frontend_api
{

// 归一化前端输出（规格书 §4.2 output_*_topic 契约）。
inline constexpr const char * kCloudTopic = "/mapping/frontend/cloud";
inline constexpr const char * kOdometryTopic = "/mapping/frontend/odometry";
inline constexpr const char * kStatusTopic = "/mapping/frontend/status";
inline constexpr const char * kExportService = "/mapping/frontend/export_artifact";

}  // namespace agt_map_frontend_api

#endif  // AGT_MAP_FRONTEND_API__FRONTEND_TOPICS_HPP_
