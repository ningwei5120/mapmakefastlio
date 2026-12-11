# agt_map_console

建图控制台（PyQt5）。它是已验证 CLI 管线（`scripts/run_mapping.sh`）的薄前端，
绝不绕过 preflight、会话锁或 artifact 校验。

## 启动

```bash
./scripts/mapping_console.sh
```

## 功能

- **读取数据集建图（rosbag2）** — 选择包含 `metadata.yaml` 的 rosbag2 目录，
  以指定回放速率启动 FAST-LIVO2 LIO-only 建图，产出 verified source
  `map_package`。可选启用 PGO 回环优化、RViz 实时观看、雷达遮挡屏蔽。
- 右侧「现有话题」面板可查询外置 overlay 中的话题列表（建图会话使用独立
  ROS domain 89，不干扰机器人运行时）。
- 「会话状态与日志」实时显示 `session.json` 状态与进程输出。

实时传感器模式不在本项目范围（规格书非目标）。
