"""在线 MID360 建图会话的 launch 组合（源 live_launch.py，commit 5f5b815）。

与离线回放的差异：
  * livox_ros_driver2（xfer_format=1 CustomMsg，multi_topic=0）替代 rosbag 回放；
    使用墙钟时间（无 --clock / use_sim_time）。
  * /livox/lidar + /livox/imu 的原始 rosbag2 录制始终写入 <output>/raw_bag，
    使该次运行可以离线重放并重新建图。
  * 监督进程决定采集何时结束（服务 / 停止文件 / 时长 / IMU 停摆）；其退出
    信号停止录制器，再经同一 verified 收尾器（mapping_export_verified）产出
    map_package。

与源实现的差异：整机底盘驱动（agt_robot_bringup）不在本项目范围，
bunker_v1 与 yhs_v1 统一走单 MID360 传感器所有者路径（robot 仅作元数据）。
"""
import atexit
from pathlib import Path
import signal

from ament_index_python.packages import get_package_share_directory
from launch.actions import (EmitEvent, ExecuteProcess, LogInfo, OpaqueFunction,
                            RegisterEventHandler)
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.events import Shutdown
from launch.events.process import SignalProcess
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

from .live_source import inspect_live_config
from .registry import ProfileError, resolve_backend
from .preflight import parse_bool, validate_number
from .session_launch import _raise_launch_error, lidar_mask_nodes, parse_lidar_mask
from .session_lock import acquire_domain_lease
from .snapshot import prepare_backend_snapshot
from .session_state import create_session, mark_session
from .frame_tf import sensor_extrinsic_tf_node


def raw_record_command(output, lidar_topic, imu_topic, extra_topics=()):
    # 雷达/IMU 对始终录制（离线重放依赖它们）；操作者勾选的话题追加在后。
    topics = [lidar_topic, imu_topic]
    for topic in extra_topics:
        if topic and topic not in topics:
            topics.append(topic)
    return ['ros2', 'bag', 'record', '--output', str(Path(output) / 'raw_bag'),
            '--storage', 'sqlite3', *topics]


def launch_live_session(context):
    """在线会话：单 MID360 传感器 + FAST-LIVO2 LIO-only + 录制 + verified 导出。"""
    def value(name):
        return LaunchConfiguration(name).perform(context)

    source = inspect_live_config(value('livox_config'), value('lidar_topic'),
                                 value('imu_topic'),
                                 validate_number(value('publish_freq'), 'publish_freq'))
    output = Path(value('output_dir')).expanduser().resolve()
    robot = value('robot').strip() or 'bunker_v1'
    if robot not in ('bunker_v1', 'yhs_v1'):
        raise ValueError(f'--robot must be bunker_v1 or yhs_v1, got {robot!r}')
    options = {
        'mode': 'live',
        'duration_seconds': validate_number(value('duration_seconds'), 'duration_seconds',
                                            allow_zero=True),
        'sensor_stall_seconds': validate_number(value('sensor_stall_seconds'),
                                                'sensor_stall_seconds', allow_zero=True),
        'startup_timeout': validate_number(value('startup_timeout'), 'startup_timeout'),
        'export_timeout': validate_number(value('export_timeout'), 'export_timeout'),
        'drain_seconds': validate_number(value('drain_seconds'), 'drain_seconds',
                                         allow_zero=True),
        'publish_freq': source.publish_freq,
        'frame_id': value('frame_id'),
        'robot': robot,
        'mapping_sensor_owner': 'single_mid360_sensor',
        'mapping_backend': value('mapping_backend').strip(),
        'backend_profile': value('backend_profile').strip(),
        **{key: parse_bool(value(key)) for key in
           ('start_rviz', 'keep_open', 'pgo_enabled')},
    }
    if value('fastlio_config').strip():
        raise ValueError('fastlio_config is retired; use backend_profile with a '
                         'validated FAST-LIVO2 profile')
    if options['export_timeout'] <= options['drain_seconds']:
        raise ValueError('export_timeout must exceed drain_seconds')
    share = Path(get_package_share_directory('agt_map_mapping'))
    try:
        profile = resolve_backend(options['mapping_backend'] or None,
                                  profile_path=options['backend_profile'] or None)
    except ProfileError as exc:
        raise ValueError(str(exc)) from exc
    backend = profile['backend']
    expected_profile_hash = value('backend_profile_source_sha256').strip()
    if expected_profile_hash and backend['profile_origin_sha256'] != expected_profile_hash:
        raise ValueError('backend profile changed after CLI preflight; '
                         'rerun with the intended profile')
    options['mapping_backend'] = backend['id']
    sensor = profile['sensor']
    mapping = profile['mapping']
    if backend['id'] != 'fast_livo2_lio':
        raise ValueError(f"live mapping does not yet support backend {backend['id']!r}")
    snapshot = prepare_backend_snapshot(profile, output, lidar_topic=source.lidar_topic,
                                        imu_topic=source.imu_topic, use_sim_time=False)
    profile = snapshot.profile
    backend, sensor, mapping = profile['backend'], profile['sensor'], profile['mapping']
    options['backend_profile_sha256'] = snapshot.profile_sha256
    options['backend_config_sha256'] = backend['config_sha256']
    text = lambda v: ParameterValue(str(v), value_type=str)
    from .yhs_live_sensor import make_sensor_node
    driver = make_sensor_node(source, options['frame_id'])
    lidar_mask = parse_lidar_mask(value('lidar_mask'))
    mask_nodes = []
    fastlivo_remappings = []
    if lidar_mask is not None:
        lidar_mask['input_topic'] = source.lidar_topic
        mask_nodes, remap = lidar_mask_nodes(lidar_mask)
        fastlivo_remappings = [remap]
        options['lidar_mask'] = lidar_mask
    nodes = [
        Node(package='fast_livo', executable='fastlivo_mapping', name='fastlivo_mapping',
             output='log', parameters=[backend['config_path']],
             remappings=fastlivo_remappings),
        Node(package='agt_mapping_frontend_adapter', executable='mapping_frontend_adapter_node',
             name='mapping_frontend_adapter', output='screen', parameters=[{
                 'backend_id': backend['id'], 'source_commit': backend['source_commit'],
                 'input_odom_topic': backend['output_odom_topic'],
                 'input_cloud_topic': backend['output_cloud_topic'],
                 'input_path_topic': backend['output_path_topic'],
                 'input_lidar_topic': source.lidar_topic, 'input_imu_topic': source.imu_topic,
                 'cloud_frame_mode': backend['output_cloud_frame_mode'],
                 'body_frame': sensor['body_frame'], 'lidar_frame': sensor['lidar_frame'],
                 'max_sync_slop_s': backend.get('max_cloud_odom_slop_s', 0.05),
                 'T_body_lidar.x': sensor['T_body_lidar_translation_m'][0],
                 'T_body_lidar.y': sensor['T_body_lidar_translation_m'][1],
                 'T_body_lidar.z': sensor['T_body_lidar_translation_m'][2],
                 'T_body_lidar.qx': sensor['T_body_lidar_quaternion_xyzw'][0],
                 'T_body_lidar.qy': sensor['T_body_lidar_quaternion_xyzw'][1],
                 'T_body_lidar.qz': sensor['T_body_lidar_quaternion_xyzw'][2],
                 'T_body_lidar.qw': sensor['T_body_lidar_quaternion_xyzw'][3],
             }]),
        Node(package='agt_map_exporters', executable='frontend_map_exporter',
             name='frontend_map_exporter', output='screen', parameters=[{
                 'output_dir': text(output), 'bag_path': str(output / 'raw_bag'),
                 'profile_path': str(snapshot.profile_path),
                 'profile_sha256': snapshot.profile_sha256,
                 'input_lidar_topic': source.lidar_topic,
                 'input_imu_topic': source.imu_topic,
                 'keyframe_distance_m': float(mapping['keyframe_distance_m']),
                 'keyframe_rotation_deg': float(mapping['keyframe_rotation_deg']),
                 'body_frame': sensor['body_frame'],
             }]),
    ]
    labels = ['FAST-LIVO2 LIO-only', 'frontend normalization adapter',
              'frontend map exporter']
    if mask_nodes:
        nodes.extend(mask_nodes)
        labels.append('lidar occluder mask')
    if options['pgo_enabled']:
        pgo_output = output / 'pgo'
        pgo_config = value('pgo_config').strip() or str(
            Path(get_package_share_directory('agt_pgo_backend')) / 'config' /
            'pgo_mid360.yaml')
        if not Path(pgo_config).is_file():
            raise ValueError(f'pgo_config does not exist: {pgo_config}')
        nodes.extend([
            Node(package='agt_pgo_backend', executable='pgo_backend_node',
                 name='pgo_backend_node', output='screen', parameters=[{
                     'input_cloud_topic': '/mapping/frontend/cloud',
                     'input_odometry_topic': '/mapping/frontend/odometry',
                     'keyframe_distance_m': float(mapping['keyframe_distance_m']),
                     'pgo_output_dir': str(pgo_output),
                 }]),
            Node(package='pgo', executable='pgo_node', name='pgo_node', output='log',
                 parameters=[{'config_path': pgo_config}]),
        ])
        labels.extend(['PGO bridge (AGT)', 'external PGO (loop closure)'])
        options['pgo_output_dir'] = str(pgo_output)
    record_topics = [topic.strip() for topic in value('record_topics').split(',')
                     if topic.strip()]
    recorder = ExecuteProcess(
        cmd=raw_record_command(output, source.lidar_topic, source.imu_topic, record_topics),
        output='screen')
    options['record_topics'] = record_topics
    ready = Node(package='agt_map_exporters', executable='mapping_wait_ready', output='screen',
                 parameters=[{'output_dir': text(output),
                              'startup_timeout': options['startup_timeout'],
                              'lidar_topic': source.lidar_topic,
                              'imu_topic': source.imu_topic,
                              'reference_mode': 'frontend',
                              'mapping_backend': backend['id'],
                              'require_publishers': True,
                              'lidar_consumer_topic': ('/livox/lidar_masked' if lidar_mask
                                                       else source.lidar_topic)}])
    supervisor = Node(package='agt_map_exporters', executable='mapping_live_supervisor',
                      output='screen',
                      parameters=[{'output_dir': text(output),
                                   'duration_seconds': options['duration_seconds'],
                                   'sensor_stall_seconds': options['sensor_stall_seconds'],
                                   'imu_topic': source.imu_topic}])
    finalizer = Node(package='agt_map_exporters', executable='mapping_export_verified',
                     output='screen',
                     parameters=[{'output_dir': text(output),
                                  'export_timeout': options['export_timeout'],
                                  'drain_seconds': options['drain_seconds'],
                                  'reference_mode': 'frontend'}])

    def fail(message):
        mark_session(output, 'failed', message)
        return [OpaqueFunction(function=_raise_launch_error, args=[message])]

    def readiness_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if event.returncode != 0:
            return fail('Live readiness failed: driver/sensor streams or consumers '
                        'missing (see session.json)')
        return [LogInfo(msg='[2/4] Sensor streams live; recording raw bag and mapping'),
                recorder, supervisor]

    # frontend_map_exporter 是 nodes[2]：导出阶段必须存活；其余前端节点与驱动
    # 在采集结束后主动停止，前端不再推流，导出前的静默窗口才能等到。
    # PGO 节点（如启用）在导出阶段仍需要，不在停止范围内。
    exporter_node = nodes[2]
    stop_nodes = [driver, nodes[0], nodes[1], *mask_nodes]
    capture_over = [False]

    def stop_frontend():
        return [EmitEvent(event=SignalProcess(
            signal_number=signal.SIGINT,
            process_matcher=(lambda action, target=target: action is target)))
            for target in stop_nodes]

    def supervisor_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if event.returncode != 0:
            return fail(f'Live supervisor ended with {event.returncode}; no export '
                        '(sensor stall or cancel)')
        # 干净关闭录制器（SIGINT 触发 rosbag2 metadata 落盘），然后导出。
        return [EmitEvent(event=SignalProcess(
            signal_number=signal.SIGINT,
            process_matcher=lambda action: action is recorder))]

    def recorder_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if not (output / 'raw_bag' / 'metadata.yaml').is_file():
            return fail('Raw bag recorder closed without metadata.yaml; refusing to '
                        'export an unreplayable run')
        mark_session(output, 'raw_bag_closed',
                     'Raw Livox recording closed; requesting verified export',
                     raw_bag=str(output / 'raw_bag'))
        capture_over[0] = True
        # 传感器驱动与前端节点停止推流，让 finalizer 的静默窗口可达成。
        return stop_frontend() + [finalizer]

    def export_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if event.returncode != 0:
            return fail('Map export/verification failed; no verified completion '
                        '(see session.json/logs)')
        if options['keep_open']:
            return [LogInfo(msg=f'Verified map: {output / "map_package"}. '
                                '--keep-open: Ctrl+C to close.')]
        return [LogInfo(msg=f'Verified map: {output / "map_package"}; '
                            f'raw bag: {output / "raw_bag"}; closing.'),
                EmitEvent(event=Shutdown(reason='Live mapping artifact verified'))]

    def critical_exit(label):
        def handler(event, ctx):
            if ctx.is_shutdown:
                return []
            if capture_over[0]:
                # 采集结束后被主动停止的驱动/前端节点：预期退出，不判失败。
                return []
            return fail(f'{label} exited unexpectedly ({event.returncode}); '
                        'stopping this live session')
        return handler

    def shutdown(event, ctx):
        mark_session(output, 'cancelled',
                     'Launch stopped before automatic verified completion')
        return []

    actions = [
        RegisterEventHandler(OnShutdown(on_shutdown=shutdown)),
        RegisterEventHandler(OnProcessExit(target_action=ready, on_exit=readiness_exit)),
        RegisterEventHandler(OnProcessExit(target_action=supervisor, on_exit=supervisor_exit)),
        RegisterEventHandler(OnProcessExit(target_action=recorder, on_exit=recorder_exit)),
        RegisterEventHandler(OnProcessExit(target_action=finalizer, on_exit=export_exit)),
    ]
    actions.extend(RegisterEventHandler(
        OnProcessExit(target_action=node, on_exit=critical_exit(label)))
        for node, label in zip(nodes, labels))
    actions.append(driver)
    actions.append(sensor_extrinsic_tf_node(sensor))
    actions.extend(nodes)
    if options['start_rviz']:
        actions.append(Node(
            package='rviz2', executable='rviz2', name='agt_mapping_rviz', output='screen',
            arguments=['-d', str(share / 'rviz' / 'mapping_v0.rviz')],
            additional_env={'SNAP': '', 'SNAP_LIBRARY_PATH': '', 'GTK_PATH': '',
                            'GTK_EXE_PREFIX': '', 'GIO_MODULE_DIR': '',
                            'GTK_IM_MODULE_FILE': ''},
        ))
    actions.append(ready)
    lease = acquire_domain_lease()
    try:
        create_session(output, source, options)
        snapshot.write()
    except Exception:
        lease.close()
        raise
    atexit.register(lease.close)
    return actions
