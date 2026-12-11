"""兼容旧版 pip 的 editable 安装入口；包清单与 pyproject.toml 保持一致。"""
from setuptools import setup

setup(
    name='agt-map',
    version='0.1.0',
    description='AGT LIO-PGO Mapping: map_package 契约、离线优化编排与建图前置检查',
    packages=['contracts', 'pipeline', 'pipeline.mapping', 'pipeline.optimization'],
    install_requires=['numpy', 'PyYAML'],
    python_requires='>=3.8',
)
