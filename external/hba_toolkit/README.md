# external/hba_toolkit —— HBA 工具链（版本钉死，不得修改源码）

`HBA -> ../../../HBA`（相对软链，指向 `~/aicode/HBA`）。

- 记录 commit：`~/aicode/HBA` 非 git 仓库（`git rev-parse` 失败），
  以可执行文件哈希固定版本，见 `docs/REBUILD_REPORT.md`。
- 覆盖方式：环境变量 `AGT_HBA_TOOLKIT` 或优化 CLI `--toolkit`。
- 接口契约（规格书 §6）：
  - `build/hba loops --dir <export>` → stdout `loops: N accepted (M verified)`，产物 `loops.jsonl`
  - `build/hba pgo --dir <export>` → stdout `error A -> B`，产物 `pose_pgo.json`
  - `build/hba ba --dir <export> --poses <pose_pgo.json> --out <pose_ba.json>`
  - `scripts/rebuild_dense_map.py --pcd-dir <export/pcd> --poses <pose_final.json> --voxel X --out map.ply`
  - `scripts/eval_map.py --voxel V <baseline> <refined>` → 表 `name points MME thick[cm] planar`
  - `scripts/make_cc_ascii.py --ply-only <map>` → `<stem>_ascii.ply`

编排器只通过 subprocess 调用以上命令，日志落盘（命令、exit、耗时、stdout/stderr）。
