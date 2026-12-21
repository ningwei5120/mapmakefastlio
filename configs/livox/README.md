# Livox 配置默认样例（MID360 / AVIA2 / MID360s）

这里保留 `livox_ros_driver2` 三种机型的官方默认 JSON 配置，供在线建图
（`scripts/run_mapping.sh --live` 或建图控制台 live 模式）直接选用，
修改其中的 IP 即可用于实际设备。

| 文件 | 配置段名 | `lidar_type` | 适用机型 |
|---|---|---|---|
| `MID360_config.json` | `MID360` | 8（Livox 系列 SDK2） | Livox MID-360（HAP 类端口布局，`host_net_info` 为对象） |
| `AVIA_config.json` | `Avia2` | 8（Livox 系列 SDK2） | Livox Avia 家族（`host_net_info` 为列表） |
| `MID360s_config.json` | `Mid360s` | 8（Livox 系列 SDK2） | Livox MID-360s（`host_net_info` 为列表） |
| `MID360s_lab_config.json` | `Mid360s` | 8（Livox 系列 SDK2） | 本机实机验证过的 MID-360s 配置（host `192.168.1.50` / lidar `192.168.1.179`） |

默认 IP（官方模板值，**用于实机前必须改成现场网络**）：

- 主机（host）：`192.168.1.5`
- 雷达（lidar）：`192.168.1.12`
- 端口：cmd 56100/56101、push 56200/56201、point 56300/56301、
  imu 56400/56401、log 56500/56501

## 实机适配步骤

1. 把所选文件复制到现场配置目录，修改两处 IP：
   - `host_net_info` 中所有 `*_ip` 字段改为本机连雷达网卡的 IP；
   - `lidar_configs[0].ip` 改为雷达自身 IP（可用 ARP 探测确认，见下）。
2. 确认本机网卡已配置该网段：`sudo ip addr add <host_ip>/24 dev <iface>`。
3. 用 preflight 校验（无 ROS 依赖）：
   `python3 -c "from pipeline.mapping.live_source import inspect_live_config; \
    print(inspect_live_config('configs/livox/MID360s_config.json'))"`
4. 雷达 IP 探测（雷达不响应 ping 属正常，用 ARP 邻居即可）：
   ```bash
   ping -I <iface> -c1 <configured_lidar_ip> >/dev/null 2>&1 || true
   ip neigh show dev <iface> | grep lladdr
   ```
   雷达上电后会出现在邻居表中；把 `lidar_configs[0].ip` 改成该地址。

## 驱动支持说明（重要）

- 本仓库内置驱动（`external/fastlivo2/deps/livox_ros_driver2` + `Livox-SDK2`）
  的配置解析器支持 `HAP`、`MID360`、`Mid360s` 三个段
  （见 `Livox-SDK2/sdk_core/parse_cfg_file.cpp` 的 `dev_type_map`），
  MID360 与 MID360s 两个文件可直接使用（本机已验证 MID360s 实机点亮）。
- `AVIA_config.json` 是官方 `AVIA2_config.json` 的原样拷贝（段名 `Avia2`），
  当前内置 SDK2 的段表里还没有 `Avia2` 映射（SDK 枚举中 `kLivoxLidarTypeAvia`
  为 7，但配置解析未接入），因此**该文件目前仅作为 Avia 家族默认参数参考**；
  使用 Avia 实机前需要把驱动的配置段表补上 `{"Avia2", kLivoxLidarTypeAvia}`
  （涉及 `external` 源码，需按仓库惯例走 `--repin` 哈希流程）。
- 本机已联调通过的 MID360s 实机配置（host `192.168.1.50` / lidar
  `192.168.1.179`）存放在 `~/livox_configs/MID360s_config.json`；
  如需以本项目样例为起点，复制 `configs/livox/MID360s_config.json` 后改这两处 IP 即可。

## 使用方法（在线建图）

```bash
bash scripts/run_mapping.sh --live --livox-config configs/livox/MID360s_config.json \
    <输出目录> --duration 60 --no-rviz
```

或打开控制台 `bash scripts/mapping_console.sh`，在「在线传感器设置」里把
「Livox 配置 JSON」指向上述文件即可。
