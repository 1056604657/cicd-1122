# 05　版本基线与离线验证

[首页](../README.md)　·　[异常处置](04-exceptions.md)　·　[内网搭建](06-setup.md)

本章用于核对手册适用版本及本地验证范围。测试不连接公司 GitLab、CCR 或集群，无法验证现场授权及网络配置。

## 代码基线校验

适用于两仓完整 Git 检出，须在内网地址替换前执行。工作目录为两仓共同父目录。校验对象是各自 `code/` 的完整 Git 树，包含文件内容、路径和 Git 文件模式。仅修改文档不会改变该值。

```bash
set -eu
check_baseline() {
  repo=$1
  expected=$2
  actual=$(git -C "$repo" rev-parse HEAD:code)
  changes=$(git -C "$repo" status --porcelain --untracked-files=all -- code/)
  if [ "$actual" != "$expected" ] || [ -n "$changes" ]; then
    echo "$repo 基线不一致，请先复核实现及对应章节" >&2
    return 1
  fi
  git -C "$repo" log -1 --format='%H'
}
check_baseline cicd-1122 000acc01aba5558463290b2179ea1a68f7e2e8a8
check_baseline gitops 86a60166dc1089a49eafd54dc3457df482bb79f3
```

输出依次为 CI 和 GitOps 仓库提交号。Confluence 页面应登记两个提交号。若检查失败，先比较改动，再更新相应条款及验证记录。此命令只核对版本，无法证明文字含义正确。ZIP 不包含 Git 元数据，须在打包端完成校验。页面中的代码链接按下方基线版本复核。

## 下载配套版本

[下载 CI 与示例 ZIP](https://github.com/1056604657/cicd-1122/archive/refs/heads/main.zip)　·　[下载 GitOps ZIP](https://github.com/1056604657/gitops/archive/refs/heads/main.zip)

ZIP 内容随主分支更新。复现 v0.13-lab 请核对[固定 CI 代码](https://github.com/1056604657/cicd-1122/tree/9068e33ddf3e8b9763413e95149407ca35ff157b/code)和[固定部署代码](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code)。通过获准渠道带入内网，保留隐藏文件和锁文件。真实配置、凭据与测试数据不得回传 GitHub。

| 用途 | 源码位置 |
|---|---|
| 应用示例 | [demo-projects](../code/demo-projects/) 中每个子目录是一个独立服务，保留隐藏文件 |
| 统一质量检查与镜像打包 | [ci-templates](../code/ci-templates/) 的 common.yml 和对应的语言配置 |
| 查看申请、审批、签名和准入 | [release-management/bridge](../code/release-management/bridge/)，实际复制时取完整 release-management |
| 查看部署差异 | [GitOps 服务目录](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/projects/project-a) 下的 base、stg 和 prd |
| 准备内网地址，检查镜像和脚本 | [intranet](../code/intranet/) 与 [tools/intranet.py](../code/tools/intranet.py) |

## 本地回归测试

解压为同级目录 `cicd-1122` 和 `gitops`。在 Linux 准备 Git 2.30+、Python 3.12、Kustomize 5.7.1、OpenSSL 3、crane 和已核验的离线 wheel。每组命令从两仓共同父目录开始，除非另有说明。

```bash
python3 -m venv .lab
. .lab/bin/activate
python -m pip --disable-pip-version-check install --no-index --find-links=/opt/wheels PyYAML==6.0.3
kustomize version
sh cicd-1122/code/tools/check.sh gitops/code
```

检查在本机回环地址临时监听，外部系统由测试程序模拟。查看每组测试的 `OK` 和最后一条命令的退出状态。v0.13-lab 的 126 项测试分为 82 项 CI 与发布规则、17 项部署检查、27 项跨仓流程。另有 10 组清单渲染和 STG 指针检查。缺少 crane 时会跳过镜像摘要测试，检查输出中有无 `skipped`。

- 看到 `simulated healthy`，说明计划发布演练走完。
- 看到 `simulated recovery`，说明故障演练按模拟预案恢复。输出的 Git 记录可用于解释快照和目标如何变化。
- 看到 `FAILED`、`ERROR` 或非零退出码，先停下检查首条报错。缺 wheel、命令不在 PATH、不能监听回环端口都需要处理。

## 单独验证两次发布与回滚

在上面的虚拟环境中运行以下命令，单独执行已计入全量回归的 9 项测试。

```bash
python3 cicd-1122/code/tests/bridge_flow.py gitops/code DeploymentCycles PairedCycle -v
```

[跨仓测试](../code/tests/bridge_flow.py)使用临时 Git 仓库和 SQLite，模拟 GitLab、Argo CD、集群与安全服务。检查两种镜像模式连续发版后能否恢复前一版，以及首次上线、缺审批、停发、超时和证据异常时的处理。现场演练步骤见[第 07 章](07-operations.md#生产回滚操作)。

## 单独执行恢复模拟

```bash
python3 cicd-1122/code/release-management/rehearse.py gitops/code --service go-api --special --sql --failure
```

这是独立的[流程模拟程序](../code/release-management/rehearse.py)。签批、DBA 回执和故障由演练数据提供。它不能生成真实授权、执行 SQL 或替生产系统回滚。真实控制路径在 [bridge/controller.py](../code/release-management/bridge/controller.py)。

## 环境差异验证

```bash
cd gitops/code
kustomize build projects/project-a/go-api/stg/cluster-a-stg/overlay
kustomize build projects/project-a/go-api/prd/cluster-a-prd/overlay
```

对比命名空间、配置和副本数。STG 一个副本，PRD 两个副本。这里的镜像是占位符，禁止直接部署。需要校验资源格式时另用离线 kubeconform 和匹配集群版本的 schema，普通渲染不包含这一步。

观察输出中的 `metadata.namespace`、`replicas`、`image` 和环境变量。公共模板不需要复制两份，差异由两套 overlay 提供。上面的命令没有写入生产目标，也没有调用 Argo CD。

**内网联调条件**　本地演练仅验证代码逻辑。只有公司批准了隔离试点，并准备好内网依赖、专用测试身份和独立演练集群后，才开始真实系统联调。

[从内网软件源开始搭建](06-setup.md)
