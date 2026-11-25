# 接手 PulseLens

从 `demo_2/` 工作。先看[项目现状](PROJECT_STATUS.md)，再从[任务板](ROADMAP.md)认领一项。产品与论文材料从[交付索引](delivery-index.md)进入。带日期的 `PROJECT_HANDOFF_2026-11-21.md`、`NEW_CHAT_PROMPT.md` 和 `.planning/` 保存历史背景，当前接管版本见项目现状。

## 开始和结束一次开发

1. 在 PowerShell 进入 `demo_2`。运行 `git rev-parse --show-toplevel` 核对仓库位置，`git status -sb` 查看分支和修改，`git log -1 --oneline` 查看最近一次存档。
2. 在任务板写明本次目标、影响的页面或数据源和验收条件。首次提交后，给一个独立任务建一个分支，例如 `git switch -c fix/report-download`。前端、数据与研究任务可在不同对话进行，写入同一份文件时由一个任务负责。
3. 日常启动用 `.\start.cmd -NoBrowser`，在本机 8000 端口打开工作台。依赖准备和 API 开发见 [README](../README.md)。验收命令示例为 `.\check.cmd --offline --output .runtime/my-task-01-offline.json`，每次选新的文件名。在线验收使用同一命令去掉 `--offline`，输出另存。当前已知索引差异见[验收记录](PROJECT_STATUS.md)。
4. 下班或换对话前，记录任务号、分支、实际改动、测试结果和遗留问题。有提交时写上提交号。交接短句可直接使用「先读 `AGENTS.md` 和 `docs/PROJECT_STATUS.md`，认领 `docs/ROADMAP.md` 的任务 ___，按这一行的完成条件验收。」

## 查看本地存档

- 首次存档包含后端、前端、研究与验证脚本、依赖清单、启动脚本、说明文档和选定的展示素材。`git ls-files` 可查看已跟踪文件。以后提交前用 `git ls-files --others --exclude-standard` 查看新增候选，用 `git diff --cached --stat` 复核暂存内容。
- `.gitignore` 本身也列在 1.31.0 发布清单中。其已有规则排除运行目录、数据库目录、虚拟环境、依赖和构建产物。[补充忽略规则](git-local-excludes.txt)在本仓库的 `.git/info/exclude` 生效，另行排除本机配置、私钥、数据库副本、成片与图册包。`.gitattributes` 保留原始换行字节，避免 Windows 检出文件时改变发布哈希。
- **在新克隆或重新初始化的仓库中**，首次查看候选文件前，在仓库根目录运行下面的 PowerShell 命令一次。它保留已有的本地排除规则。`git check-ignore -v -- .env.local` 可核对规则来源。下次评审发布清单时可将通用规则并入 `.gitignore`。

```powershell
$excludeFile = git rev-parse --git-path info/exclude
Add-Content -LiteralPath $excludeFile -Value (Get-Content -Encoding utf8 docs/git-local-excludes.txt) -Encoding utf8
```

- 本仓库已设置所有者指定的 Git 署名 protector 和邮箱。用 GitHub Desktop 查看历史时，在「File → Add Local Repository」选择已有的 `demo_2`，然后在 History 中打开「保存 PulseLens 1.31.0 接管快照与项目管理规范」。对外发布另行确认。

## 从备份恢复

1. 打开工作区下的 `本地备份/PulseLens-接管-20261125/`。其中 `demo_2/` 和 `数据集/` 与工作目录保持相同相对位置，`SHA256SUMS.txt` 逐项记录副本文件摘要。恢复时先复制到新的空目录。保留原备份供回查。
2. 在该副本的顶层运行以下 PowerShell 核对所有成员。任一缺失或不一致都会报出相对路径。

```powershell
foreach ($line in Get-Content -Encoding utf8 -LiteralPath 'SHA256SUMS.txt') {
    $hash, $relative = $line -split '  ', 2
    if (!(Test-Path -LiteralPath $relative -PathType Leaf) -or
        (Get-FileHash -Algorithm SHA256 -LiteralPath $relative).Hash -ne $hash) {
        throw "备份校验失败：$relative"
    }
}
```

3. 从恢复出来的 `demo_2` 按 README 准备 Python 和 Node 依赖。`setup.cmd` 会重建前端，复核原发布时请将备份的 `frontend/dist/` 复制回工作副本。核对[离线验收](PROJECT_STATUS.md)并启动 SQLite 工作台，查看三个数据源的行数、快手冻结实验和报告下载。备份按源码快照保存，Git 提交历史从首次提交开始。
4. MySQL 使用独立实例和凭据，按[项目 MySQL 指南](mysql-guide.md)生成逻辑备份及外部 SHA 收据，并在空目标库演练恢复。另存私有配置时使用个人控制的安全位置。将备份转存异盘后，在任务板登记日期和校验结果。
