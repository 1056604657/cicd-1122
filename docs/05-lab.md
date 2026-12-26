# 05　下载代码，在没有集群时演练

[首页](../README.md)　·　[上一章　异常处置](04-exceptions.md)　·　[下一章　内网搭建](06-setup.md)

**这一步适合没有公司实验环境时练习。** 用本地临时目录模拟一次成功发版和一次失败恢复，观察部署文件、审批和 Git 历史的关系。无需提供公司凭据，命令不会连接公司环境。

## 下载配套版本

[下载 CI 与示例 ZIP](https://github.com/1056604657/cicd-1122/archive/refs/heads/main.zip)　·　[下载 GitOps ZIP](https://github.com/1056604657/gitops/archive/refs/heads/main.zip)

上方 ZIP 跟随主分支。复现 v0.12-lab 请核对[固定 CI 代码](https://github.com/1056604657/cicd-1122/tree/e7e8716d601d7e7debd96acc61a8712cf96f3e49/code)和[固定部署代码](https://github.com/1056604657/gitops/tree/543bb56fab41a4eea929208ee9ff9a913148ab5c/code)。通过获准渠道带入内网，保留隐藏文件和锁文件。真实配置、凭据与测试数据不得回传 GitHub。

| 想取用的内容 | 在哪一份代码里 |
|---|---|
| 挑一个可运行的示例 | [demo-projects](../code/demo-projects/) 中每个子目录是一个独立服务，保留隐藏文件 |
| 统一质量检查与镜像打包 | [ci-templates](../code/ci-templates/) 的 common.yml 和对应的语言配置 |
| 查看申请、审批、签名和准入 | [release-management/bridge](../code/release-management/bridge/)，实际复制时取完整 release-management |
| 查看部署差异 | [GitOps 服务目录](https://github.com/1056604657/gitops/tree/main/code/projects/project-a) 下的 base、stg 和 prd |
| 准备内网地址，检查镜像和脚本 | [intranet](../code/intranet/) 与 [tools/intranet.py](../code/tools/intranet.py) |

## 跑一遍本地检查

解压为同级目录 `cicd-1122` 和 `gitops`。在 Linux 准备 Git 2.30+、Python 3.12、Kustomize 5.7.1、OpenSSL 3 和已核验的离线 wheel。每组命令从两仓共同父目录开始，除非另有说明。

```bash
python3 -m venv .lab
. .lab/bin/activate
python -m pip --disable-pip-version-check install --no-index --find-links=/opt/wheels PyYAML==6.0.3
kustomize version
sh cicd-1122/code/tools/check.sh gitops/code
```

检查在本机回环地址临时监听，外部系统由测试程序模拟。查看每组测试的 `OK` 和最后一条命令的退出状态。v0.12-lab 的 92 项测试分为 61 项 CI 与发布规则、13 项部署检查、18 项跨仓流程。另有 10 组清单渲染和 STG 指针检查。

- 看到 `simulated healthy`，说明计划发布演练走完。
- 看到 `simulated recovery`，说明故障演练按模拟预案恢复。输出的 Git 记录可用于解释快照和目标如何变化。
- 看到 `FAILED`、`ERROR` 或非零退出码，先停下检查首条报错。缺 wheel、命令不在 PATH、不能监听回环端口都需要处理。

## 只看一次故障恢复

```bash
python3 cicd-1122/code/release-management/rehearse.py gitops/code --service go-api --special --sql --failure
```

这是独立的[流程模拟程序](../code/release-management/rehearse.py)。签批、DBA 回执和故障由演练数据提供。它不能生成真实授权、执行 SQL 或替生产系统回滚。真实控制路径在 [bridge/controller.py](../code/release-management/bridge/controller.py)。

## 对比两个环境

```bash
cd gitops/code
kustomize build projects/project-a/go-api/stg/cluster-a-stg/overlay
kustomize build projects/project-a/go-api/prd/cluster-a-prd/overlay
```

对比命名空间、配置和副本数。STG 一份，PRD 两份。这里的镜像是占位符，禁止直接部署。需要校验资源格式时另用离线 kubeconform 和匹配集群版本的 schema，普通渲染不包含这一步。

观察输出中的 `metadata.namespace`、`replicas`、`image` 和环境变量。公共模板不需要复制两份，差异由两套 overlay 提供。上面的命令没有写入生产目标，也没有调用 Argo CD。

**下一步的条件**　上述演练只能验证本机代码逻辑。只有公司批准了隔离试点，并准备好内网依赖、专用测试身份和独立演练集群后，才开始真实系统联调。

[下一章　从内网软件源开始搭建 →](06-setup.md)
