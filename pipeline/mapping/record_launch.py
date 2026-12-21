"""仅录制数据集：Livox 驱动 + rosbag2 录制（不启动 FAST-LIVO2 建图/导出）。

产出 `<output>/raw_bag`（rosbag2 目录，含 metadata.yaml），可之后在「数据集建图」
（rosbag2 回放）模式直接重放建图。结束方式与在线建图一致：服务
`/mapping/session/finish`、停止文件 `STOP_MAPPING`、`--duration` 到时，
或 IMU 停摆超时（判定失败）。
"""
import atexit
from pathlib import Path
import signal

from launch.actions import (EmitEvent, ExecuteProcess, LogInfo, OpaqueFunction,
                            RegisterEventHandler)
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.events import Shutdown
from launch.events.process import SignalProcess
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

from .live_source import inspect_live_config
from .preflight import parse_bool, validate_number
from .session_launch import _raise_launch_error
from .session_lock import acquire_domain_lease
from .session_state import create_session, mark_session
from .yhs_live_sensor import make_sensor_node
from .live_launch import raw_record_command


def launch_record_session(context):
    """仅录制：单 MID360 驱动 + rosbag2 录制 + 结束监督，不建图不导出。"""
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
        'mode': 'record',
        'duration_seconds': validate_number(value('duration_seconds'), 'duration_seconds',
                                            allow_zero=True),
        'sensor_stall_seconds': validate_number(value('sensor_stall_seconds'),
                                                'sensor_stall_seconds', allow_zero=True),
        'publish_freq': source.publish_freq,
        'frame_id': value('frame_id'),
        'robot': robot,
        'mapping_sensor_owner': 'single_mid360_sensor',
        'keep_open': parse_bool(value('keep_open')),
    }
    text = lambda v: ParameterValue(str(v), value_type=str)
    driver = make_sensor_node(source, options['frame_id'])
    record_topics = [topic.strip() for topic in value('record_topics').split(',')
                     if topic.strip()]
    options['record_topics'] = record_topics
    recorder = ExecuteProcess(
        cmd=raw_record_command(output, source.lidar_topic, source.imu_topic, record_topics),
        output='screen')
    supervisor = Node(package='agt_map_exporters', executable='mapping_live_supervisor',
                      output='screen',
                      parameters=[{'output_dir': text(output),
                                   'duration_seconds': options['duration_seconds'],
                                   'sensor_stall_seconds': options['sensor_stall_seconds'],
                                   'imu_topic': source.imu_topic,
                                   'session_label': 'Live MID360 dataset recording'}])

    def fail(message):
        mark_session(output, 'failed', message)
        return [OpaqueFunction(function=_raise_launch_error, args=[message])]

    capture_over = [False]

    def supervisor_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if event.returncode != 0:
            return fail(f'Record-only supervisor ended with {event.returncode}; '
                        'no dataset completed (sensor stall or cancel)')
        capture_over[0] = True
        # SIGINT 触发 rosbag2 metadata.yaml 落盘。
        return [EmitEvent(event=SignalProcess(
            signal_number=signal.SIGINT,
            process_matcher=lambda action: action is recorder))]

    def stop_driver():
        return [EmitEvent(event=SignalProcess(
            signal_number=signal.SIGINT,
            process_matcher=lambda action, target=driver: action is target))]

    def recorder_exit(event, ctx):
        if ctx.is_shutdown:
            return []
        if not (output / 'raw_bag' / 'metadata.yaml').is_file():
            return fail('Raw bag recorder closed without metadata.yaml; '
                        'refusing to claim a replayable dataset')
        mark_session(output, 'completed', 'Raw Livox dataset recorded',
                     raw_bag=str(output / 'raw_bag'))
        if options['keep_open']:
            return stop_driver() + [
                LogInfo(msg=f'Raw dataset: {output / "raw_bag"}. '
                            '--keep-open: Ctrl+C to close.')]
        return [LogInfo(msg=f'Raw dataset recorded: {output / "raw_bag"}; closing.')] + \
            stop_driver() + [EmitEvent(event=Shutdown(reason='Raw dataset recording complete'))]

    def critical_exit(label):
        def handler(event, ctx):
            if ctx.is_shutdown or capture_over[0]:
                return []
            return fail(f'{label} exited unexpectedly ({event.returncode}); '
                        'stopping this recording session')
        return handler

    def shutdown(event, ctx):
        mark_session(output, 'cancelled',
                     'Launch stopped before dataset recording completed')
        return []

    actions = [
        RegisterEventHandler(OnShutdown(on_shutdown=shutdown)),
        RegisterEventHandler(OnProcessExit(target_action=supervisor, on_exit=supervisor_exit)),
        RegisterEventHandler(OnProcessExit(target_action=recorder, on_exit=recorder_exit)),
        RegisterEventHandler(OnProcessExit(
            target_action=driver, on_exit=critical_exit('Livox MID360 driver'))),
        driver, recorder, supervisor,
    ]
    lease = acquire_domain_lease()
    try:
        create_session(output, source, options)
    except Exception:
        lease.close()
        raise
    atexit.register(lease.close)
    return actions
