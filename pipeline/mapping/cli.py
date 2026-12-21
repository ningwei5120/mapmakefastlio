"""建图 CLI（源 bringup/agt_mapping_bringup/cli.py，commit 5f5b815；规格书 §5 精简）。

保留：--dry-run / --setup / --backend-profile / --rate / --no-pgo / --no-rviz。
去掉：--live（实时传感器，非目标）、product pipeline、capabilities 与老布局分支。
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shlex
import sys

from pipeline.mapping.preflight import (
    PreflightError, check_output, inspect_dataset, validate_number,
)
from pipeline.mapping.live_source import (
    DEFAULT_FRAME_ID, DEFAULT_IMU_TOPIC, DEFAULT_LIDAR_TOPIC,
    host_interface_hint, inspect_live_config, require_host_ip_owned,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def parser():
    result = argparse.ArgumentParser(
        prog='run_mapping.sh',
        description='MID360 rosbag -> FAST-LIVO2 LIO-only -> verified source map package '
                    '(AGT Map)',
        epilog='Input bag is read-only. Existing nonempty outputs are never overwritten. '
               'Ctrl+C cancels without automatic partial-map export.')
    result.add_argument('bag', nargs='?', help='rosbag2 directory containing metadata.yaml')
    result.add_argument('output', nargs='?',
                        help='New/empty run directory (default: <repo>/runs/<bag>_<timestamp>)')
    result.add_argument('--rate', default=1.0, type=float, help='Playback speed, default 1.0')
    result.add_argument('--backend', default=None,
                        help='mapping backend profile id (default: fast_livo2_lio)')
    result.add_argument('--backend-profile', help='Mounted complete FAST-LIVO2 profile: '
                        'native config path/hash, source revision and frame extrinsics')
    result.add_argument('--lidar-topic', default='auto',
                        help='CustomMsg topic, default: auto-detect unique stream')
    result.add_argument('--imu-topic', default='auto',
                        help='Imu topic (or Odometry for lio_odom bags), default: auto-detect')
    rviz = result.add_mutually_exclusive_group()
    rviz.add_argument('--rviz', dest='rviz', action='store_true', help='Open RViz')
    rviz.add_argument('--no-rviz', '--headless', dest='rviz', action='store_false',
                      help='Run without RViz')
    result.set_defaults(rviz=None)
    result.add_argument('--start-paused', action='store_true', help='Start the rosbag player paused')
    result.add_argument('--manual-export', action='store_true',
                        help='Stay open after playback; do not request export')
    result.add_argument('--keep-open', action='store_true',
                        help='Keep nodes/RViz open after a verified export')
    result.add_argument('--startup-timeout', type=float, default=45.0,
                        help='Readiness deadline in wall seconds')
    result.add_argument('--export-timeout', type=float, default=180.0,
                        help='Total drain/export/verify wall seconds')
    result.add_argument('--drain-seconds', type=float, default=3.0,
                        help='Frontend quiet window after playback')
    pgo = result.add_mutually_exclusive_group()
    pgo.add_argument('--pgo', dest='pgo', action='store_true',
                     help='Add the pinned external PGO loop-closure backend (not default)')
    pgo.add_argument('--no-pgo', dest='pgo', action='store_false',
                     help='Keep the LIO-only path without PGO (default)')
    result.set_defaults(pgo=False)
    result.add_argument('--pgo-config', default='',
                        help='External PGO YAML; defaults to the agt_pgo_backend MID360 profile')
    result.add_argument('--domain-id', type=int, default=89,
                        help='Dedicated local ROS domain, default 89 (0..101)')
    result.add_argument('--ros-setup', default='/opt/ros/humble/setup.bash',
                        help='Base ROS setup.bash')
    result.add_argument('--setup',
                        help='Workspace overlay setup.bash (default: <repo>/install/setup.bash)')
    result.add_argument('--dry-run', action='store_true',
                        help='Check input and print plan; no ROS nodes or output writes')
    result.add_argument('--lidar-mask', default='',
                        help='Occluder mask for the LIO input: '
                             'az_min,az_max,el_min,el_max,r_min,r_max (degrees/metres)')
    live = result.add_argument_group('live MID360 mode（在线传感器）')
    live.add_argument('--live', action='store_true',
                      help='Map from a connected MID360 instead of a bag; always records '
                           'a raw bag under <output>/raw_bag. Finish with the console button '
                           'or: ros2 service call /mapping/session/finish std_srvs/srv/Trigger "{}"')
    live.add_argument('--record-only', dest='record_only', action='store_true',
                      help='With --live: only record the raw MID360 dataset into '
                           '<output>/raw_bag (no FAST-LIVO2 mapping, no map_package export). '
                           'The recorded bag can later be replayed with dataset mode.')
    live.add_argument('--robot', choices=('bunker_v1', 'yhs_v1'), default='bunker_v1',
                      help='sensor owner label; both use the single MID360 driver path')
    live.add_argument('--livox-config',
                      help='livox_ros_driver2 MID360 JSON (required for --live)')
    live.add_argument('--publish-freq', type=float, default=10.0,
                      help='Livox publish frequency Hz (5/10/20/50)')
    live.add_argument('--frame-id', default=DEFAULT_FRAME_ID, help='Livox driver frame_id')
    live.add_argument('--duration', type=float, default=0.0,
                      help='Stop capture automatically after N seconds (0 = manual finish)')
    live.add_argument('--sensor-stall-seconds', type=float, default=5.0,
                      help='Abort (no export) when no IMU samples arrive for this long; '
                           '0 disables')
    live.add_argument('--record-topics', default='',
                      help='Comma-separated extra ROS topics recorded into '
                           '<output>/raw_bag (lidar/IMU always recorded)')
    return result


def normalize_negative_values(argv):
    """把 `--lidar-mask -51,40,...` 之类归一为 `--lidar-mask=-51,40,...`。

    argparse 会把以 `-` 开头、又不是纯数字的值当作选项，报
    "argument --lidar-mask: expected one argument"；而屏蔽值的方位角
    下界默认就是负数，必须走 `=` 形式才安全。

    通用做法：任何 `--option VALUE` 形式里，若 VALUE 形如「负号开头且包含
    逗号/冒号（如 `-51,40,-20,20,0,3`）或形如负数」，都归一为 `--option=VALUE`。
    纯负数（如 `--rate -1`）本就该被 argparse 当作选项值，不需要改写。
    """
    result = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token.startswith('--') and '=' not in token and index + 1 < len(argv):
            value = argv[index + 1]
            if _is_negative_value(value):
                result.append(f'{token}={value}')
                index += 2
                continue
        result.append(token)
        index += 1
    return result


def _is_negative_value(value):
    """`-51,40,-20,20,0,3`、`-1`、`-0.5` 这类负数值为 True；`-f`、`-n` 这类短选项为 False。"""
    if not value.startswith('-') or value.startswith('--'):
        return False
    return bool(re.fullmatch(r'-[0-9][0-9.,:\-eE+]*', value))


def _backend_setup(profile):
    if profile['backend'].get('setup_path'):
        return Path(profile['backend']['setup_path']).expanduser().resolve()
    source = Path(profile['backend']['source_path']).expanduser().resolve()
    repository = source
    while repository != repository.parent and not (repository / '.git').exists():
        repository = repository.parent
    if (repository / '.git').exists():
        return repository / 'install' / 'setup.bash'
    for executable in profile['backend'].get('required_executables', []):
        for parent in Path(executable).expanduser().parents:
            if parent.name == 'install':
                return parent / 'setup.bash'
    raise PreflightError(f"Cannot locate FAST-LIVO2 workspace root from {source}")


def _require_environment(ros_setup, backend_setup, setup):
    if not ros_setup.is_file():
        raise PreflightError(f'ROS setup not found: {ros_setup}. Use a ROS 2 Humble environment '
                             'or specify --ros-setup. --dry-run works without ROS.')
    if not setup.is_file():
        raise PreflightError(f'Workspace setup not found: {setup}. Build the mapping workspace '
                             '(colcon build) or choose --setup explicitly.')
    if backend_setup is not None and not backend_setup.is_file():
        raise PreflightError(f'FAST-LIVO2 backend setup not found: {backend_setup}. Build/source '
                             'the external overlay recorded by the selected profile.')


def _launch(repository, ros_setup, backend_setup, setup, command, environment):
    env = dict(os.environ, **environment)
    launcher = repository / 'scripts' / 'mapping_launch_env.sh'
    # 以脚本文件转发 argv，绝不 eval 或二次解析命令字符串。
    os.execvpe('/bin/bash', ['bash', str(launcher), str(ros_setup),
                             '' if backend_setup is None else str(backend_setup),
                             str(setup), *command], env)


def _run_record_only(args, repository, source, setup, ros_setup, environment):
    """仅录制数据集：Livox 驱动 + rosbag2 录制，不启动 FAST-LIVO2/导出。"""
    if args.pgo or args.pgo_config:
        raise PreflightError('--record-only records the raw dataset only; --pgo does not apply')
    if args.lidar_mask.strip():
        raise PreflightError('--record-only records raw sensor data; --lidar-mask only filters '
                             'mapping input and does not apply')
    default = repository / 'runs' / (
        'dataset_mid360_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    output = check_output(args.output or default, source.path)
    parameters = {
        'livox_config': str(source.path), 'output_dir': str(output),
        'robot': args.robot, 'lidar_topic': source.lidar_topic,
        'imu_topic': source.imu_topic, 'publish_freq': source.publish_freq,
        'frame_id': args.frame_id, 'duration_seconds': args.duration,
        'sensor_stall_seconds': args.sensor_stall_seconds,
        'keep_open': args.keep_open,
    }
    if args.record_topics.strip():
        parameters['record_topics'] = args.record_topics.strip()
    command = ['ros2', 'launch', 'agt_map_mapping', 'mapping_record_only.launch.py']
    command += [f'{key}:={str(value).lower() if isinstance(value, bool) else value}'
                for key, value in parameters.items()]
    plan = {
        'mode': 'dry-run' if args.dry_run else 'record',
        'record_only': True, 'robot': args.robot,
        'livox_config': str(source.path), 'host_ip': source.host_ip,
        'lidar_ip': source.lidar_ip, 'lidar_topic': source.lidar_topic,
        'imu_topic': source.imu_topic, 'publish_freq': source.publish_freq,
        'raw_bag': str(output / 'raw_bag'), 'output': str(output),
        'overlay': str(setup), 'ros_setup': str(ros_setup),
        'environment': environment, 'command': command,
        'network_hint': host_interface_hint(source.host_ip),
        'runtime_checked': False,
    }
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    _require_environment(ros_setup, None, setup)
    require_host_ip_owned(source.host_ip)
    print(f'Live MID360 dataset recording mode: host {source.host_ip} <- lidar '
          f'{source.lidar_ip} ({source.path})')
    print(f'Topics: {source.lidar_topic}, {source.imu_topic}')
    print(f'Output: {output}\nRaw bag: {output / "raw_bag"}')
    print(f'Overlay: {setup}\nIsolated local ROS domain: {args.domain_id}')
    print('Finish recording in the SAME domain:')
    print(f'ROS_DOMAIN_ID={args.domain_id} ROS_LOCALHOST_ONLY=1 ros2 service call '
          '/mapping/session/finish std_srvs/srv/Trigger "{}"')
    print('Launch: ' + shlex.join(command), flush=True)
    _launch(repository, ros_setup, None, setup, command, environment)
    return 0


def main(argv=None):
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser().parse_args(normalize_negative_values(raw_argv))
    if args.record_only:
        args.live = True
    repository = Path(os.environ.get('AGT_MAP_REPOSITORY', REPO_ROOT))
    try:
        if args.record_only:
            selected_backend = 'record_only'
            args.backend_profile_source_sha256 = ''
            backend_setup = None
        else:
            from pipeline.mapping.registry import ProfileError, resolve_backend
            try:
                selected_profile = resolve_backend(
                    args.backend, profile_path=args.backend_profile,
                    check_sources=bool(args.backend_profile))
                selected_backend = selected_profile['backend']['id']
                args.backend_profile_source_sha256 = \
                    selected_profile['backend']['profile_origin_sha256']
            except ProfileError as exc:
                raise PreflightError(str(exc)) from exc
            if selected_backend != 'fast_livo2_lio':
                raise PreflightError(
                    f'this verified mapping session currently supports fast_livo2_lio only, '
                    f'got {selected_backend}')
            backend_setup = _backend_setup(selected_profile)
        for name in ('rate', 'startup_timeout', 'export_timeout', 'drain_seconds'):
            setattr(args, name,
                    validate_number(getattr(args, name), name,
                                    allow_zero=name == 'drain_seconds'))
        if args.export_timeout <= args.drain_seconds:
            raise PreflightError('--export-timeout must exceed --drain-seconds')
        if not 0 <= args.domain_id <= 101:
            raise PreflightError('--domain-id must be between 0 and 101')
        if args.setup:
            setup = Path(args.setup).expanduser().resolve()
        else:
            setup = repository / 'install' / 'setup.bash'
        ros_setup = Path(args.ros_setup).expanduser().resolve()
        start_rviz = args.rviz if args.rviz is not None else bool(
            os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
        environment = {'ROS_DOMAIN_ID': str(args.domain_id), 'ROS_LOCALHOST_ONLY': '1'}
        if args.live:
            if args.bag and not args.output:
                # `--live OUTPUT` 是自然写法：位置参数即输出目录。
                args.bag, args.output = None, args.bag
            if args.bag:
                raise PreflightError('--live does not take a bag; the sensor is the input')
            if args.start_paused or args.manual_export:
                raise PreflightError('--start-paused/--manual-export apply to bag replay only')
            if not args.livox_config:
                raise PreflightError('--live requires --livox-config <MID360 JSON>')
            for name in ('duration', 'sensor_stall_seconds'):
                setattr(args, name,
                        validate_number(getattr(args, name), name, allow_zero=True))
            lidar_topic = DEFAULT_LIDAR_TOPIC if args.lidar_topic == 'auto' \
                else args.lidar_topic
            imu_topic = DEFAULT_IMU_TOPIC if args.imu_topic == 'auto' else args.imu_topic
            source = inspect_live_config(args.livox_config, lidar_topic, imu_topic,
                                         args.publish_freq)
            if args.record_only:
                return _run_record_only(args, repository, source, setup, ros_setup,
                                        environment)
            default = repository / 'runs' / (
                'live_mid360_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
            output = check_output(args.output or default, source.path)
            parameters = {
                'livox_config': str(source.path), 'output_dir': str(output),
                'robot': args.robot, 'lidar_topic': source.lidar_topic,
                'imu_topic': source.imu_topic, 'publish_freq': source.publish_freq,
                'frame_id': args.frame_id, 'duration_seconds': args.duration,
                'sensor_stall_seconds': args.sensor_stall_seconds,
                'reference_mode': 'frontend', 'mapping_backend': selected_backend,
                'backend_profile_source_sha256': args.backend_profile_source_sha256,
                'start_rviz': start_rviz, 'keep_open': args.keep_open,
                'startup_timeout': args.startup_timeout,
                'export_timeout': args.export_timeout,
                'drain_seconds': args.drain_seconds,
                'pgo_enabled': bool(args.pgo),
            }
            if args.pgo_config:
                parameters['pgo_config'] = str(Path(args.pgo_config).expanduser().resolve())
            if args.record_topics.strip():
                parameters['record_topics'] = args.record_topics.strip()
            if args.backend_profile:
                parameters['backend_profile'] = str(
                    Path(args.backend_profile).expanduser().resolve())
            if args.lidar_mask.strip():
                parameters['lidar_mask'] = args.lidar_mask.strip()
            command = ['ros2', 'launch', 'agt_map_mapping',
                       'mapping_live_mid360.launch.py']
            command += [f'{key}:={str(value).lower() if isinstance(value, bool) else value}'
                        for key, value in parameters.items()]
            plan = {
                'mode': 'dry-run' if args.dry_run else 'live',
                'robot': args.robot, 'mapping_backend': selected_backend,
                'livox_config': str(source.path), 'host_ip': source.host_ip,
                'lidar_ip': source.lidar_ip, 'lidar_topic': source.lidar_topic,
                'imu_topic': source.imu_topic, 'publish_freq': source.publish_freq,
                'raw_bag': str(output / 'raw_bag'), 'output': str(output),
                'overlay': str(setup), 'ros_setup': str(ros_setup),
                'backend_overlay': str(backend_setup),
                'environment': environment, 'command': command,
                'network_hint': host_interface_hint(source.host_ip),
                'runtime_checked': False,
            }
            if args.dry_run:
                print(json.dumps(plan, ensure_ascii=False, indent=2))
                return 0
            _require_environment(ros_setup, backend_setup, setup)
            require_host_ip_owned(source.host_ip)
            print(f'Live MID360: host {source.host_ip} <- lidar {source.lidar_ip} '
                  f'({source.path})')
            print(f'Topics: {source.lidar_topic}, {source.imu_topic}')
            print(f'Output: {output}\nRaw bag: {output / "raw_bag"}')
            print(f'Overlay: {setup}\nIsolated local ROS domain: {args.domain_id}')
            print('Finish the capture in the SAME domain:')
            print(f'ROS_DOMAIN_ID={args.domain_id} ROS_LOCALHOST_ONLY=1 ros2 service call '
                  '/mapping/session/finish std_srvs/srv/Trigger "{}"')
            print('Launch: ' + shlex.join(command), flush=True)
            _launch(repository, ros_setup, backend_setup, setup, command, environment)
        if not args.bag:
            raise PreflightError('a rosbag2 directory is required (or use --live)')
        bag = inspect_dataset(args.bag, args.lidar_topic, args.imu_topic)
        output_name = bag.path.name
        if bag.dataset_manifest:
            output_name = Path(args.bag).expanduser().resolve().name
        default = repository / 'runs' / (
            output_name + '_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        output = check_output(args.output or default, bag.path)
        if bag.dataset_manifest:
            # 描述目录同样是只读输入：输出不得落在其内部。
            check_output(args.output or default, Path(args.bag))
        parameters = {
            'bag_path': str(bag.path), 'output_dir': str(output),
            'lidar_topic': bag.lidar_topic, 'imu_topic': bag.imu_topic,
            'reference_mode': 'frontend', 'mapping_backend': selected_backend,
            'backend_profile_source_sha256': args.backend_profile_source_sha256,
            'playback_rate': args.rate, 'start_rviz': start_rviz,
            'start_paused': args.start_paused, 'auto_export': not args.manual_export,
            'keep_open': args.keep_open, 'startup_timeout': args.startup_timeout,
            'export_timeout': args.export_timeout, 'drain_seconds': args.drain_seconds,
            'pgo_enabled': bool(args.pgo),
        }
        if args.pgo_config:
            parameters['pgo_config'] = str(Path(args.pgo_config).expanduser().resolve())
        if args.backend_profile:
            parameters['backend_profile'] = str(Path(args.backend_profile).expanduser().resolve())
        if args.lidar_mask.strip():
            parameters['lidar_mask'] = args.lidar_mask.strip()
        command = ['ros2', 'launch', 'agt_map_mapping', 'mapping_v0.launch.py']
        command += [f'{key}:={str(value).lower() if isinstance(value, bool) else value}'
                    for key, value in parameters.items()]
        plan = {
            'mode': 'dry-run' if args.dry_run else 'mapping', 'bag': str(bag.path),
            'backend': selected_backend,
            'duration_seconds': bag.duration_seconds, 'message_count': bag.message_count,
            'lidar_topic': bag.lidar_topic, 'imu_topic': bag.imu_topic,
            'source_mode': getattr(bag, 'source_mode', 'custom_lio'),
            'output': str(output), 'overlay': str(setup), 'ros_setup': str(ros_setup),
            'backend_overlay': str(backend_setup),
            'environment': environment, 'command': command,
            'runtime_checked': False,
        }
        if bag.dataset_manifest:
            plan['dataset_descriptor'] = str(Path(args.bag).expanduser().resolve())
            plan['dataset_manifest'] = bag.dataset_manifest
        if args.dry_run:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        _require_environment(ros_setup, backend_setup, setup)
        print(f'Input: {bag.path}\nTopics: {bag.lidar_topic}, {bag.imu_topic}\nOutput: {output}')
        print(f'Overlay: {setup}\nIsolated local ROS domain: {args.domain_id}')
        print('Run controls in the SAME domain (do not use the robot runtime domain):')
        prefix = f'ROS_DOMAIN_ID={args.domain_id} ROS_LOCALHOST_ONLY=1 ros2 service call'
        print(prefix + ' /rosbag2_player/pause rosbag2_interfaces/srv/Pause "{}"')
        print(prefix + ' /rosbag2_player/resume rosbag2_interfaces/srv/Resume "{}"')
        print('Launch: ' + shlex.join(command), flush=True)
        _launch(repository, ros_setup, backend_setup, setup, command, environment)
    except (PreflightError, OSError) as exc:
        print(f'Mapping preflight failed: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
