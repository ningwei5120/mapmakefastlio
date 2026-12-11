"""建图 CLI（源 bringup/agt_mapping_bringup/cli.py，commit 5f5b815；规格书 §5 精简）。

保留：--dry-run / --setup / --backend-profile / --rate / --no-pgo / --no-rviz。
去掉：--live（实时传感器，非目标）、product pipeline、capabilities 与老布局分支。
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import sys

from pipeline.mapping.preflight import PreflightError, check_output, inspect_bag, validate_number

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
    return result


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
    if not backend_setup.is_file():
        raise PreflightError(f'FAST-LIVO2 backend setup not found: {backend_setup}. Build/source '
                             'the external overlay recorded by the selected profile.')


def _launch(repository, ros_setup, backend_setup, setup, command, environment):
    env = dict(os.environ, **environment)
    launcher = repository / 'scripts' / 'mapping_launch_env.sh'
    # 以脚本文件转发 argv，绝不 eval 或二次解析命令字符串。
    os.execvpe('/bin/bash', ['bash', str(launcher), str(ros_setup), str(backend_setup),
                             str(setup), *command], env)


def main(argv=None):
    args = parser().parse_args(argv)
    repository = Path(os.environ.get('AGT_MAP_REPOSITORY', REPO_ROOT))
    try:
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
        if not args.bag:
            raise PreflightError('a rosbag2 directory is required')
        if args.setup:
            setup = Path(args.setup).expanduser().resolve()
        else:
            setup = repository / 'install' / 'setup.bash'
        ros_setup = Path(args.ros_setup).expanduser().resolve()
        start_rviz = args.rviz if args.rviz is not None else bool(
            os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
        environment = {'ROS_DOMAIN_ID': str(args.domain_id), 'ROS_LOCALHOST_ONLY': '1'}
        bag = inspect_bag(args.bag, args.lidar_topic, args.imu_topic)
        default = repository / 'runs' / (
            bag.path.name + '_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        output = check_output(args.output or default, bag.path)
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
