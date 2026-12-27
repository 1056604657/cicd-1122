# 06　内网部署与服务接入

[首页](../README.md)　·　[离线演练](05-lab.md)　·　[运行维护与试点验收](07-operations.md)

本章供运维、GitLab 管理员及集群管理员实施。项目 PM 负责确认试点范围、责任人和验收条件。日常发布参照[生产发布操作规范](03-release.md)。示例服务为 go-api。所有 PRD 操作均指独立的模拟生产集群。

| 准备顺序 | 完成标志 |
|---|---|
| [内网软件源](#内网软件源) | 禁用公网后，从空缓存构建并运行示例 |
| [GitLab 项目与权限](#gitlab-项目与权限) | 供应商可以合并测试代码，不能改部门模板或批准生产 |
| [执行身份与服务登记](#执行身份与服务登记) | 审批、写镜像、签名、部署各自使用受限身份 |
| [历史项目双镜像接入](#历史项目双镜像接入) | 仅模式 B 需要。验证配置差异及生产包隔离测试 |
| [接入集群](#接入集群) | 测试和模拟生产各自只跟踪本服务的部署目标 |
| [模拟生产准入](#模拟生产准入) | 集群拒绝未经授权的写入，能查到拒绝记录 |

先准备相互隔离的试点账号、网络、机器和集群。沿用[离线演练的目录与软件](05-lab.md#本地回归测试)。以下 `cd` 从两仓共同父目录开始，每段使用新终端，特别说明的连续操作除外。将示例域名、ID、目录换成内部审核过的值。保持调度关闭，逐项验证后再接通。

## 内网软件源

按[镜像清单](../code/intranet/images.json)从获准的同步渠道将镜像导入内网，核对导入前后的摘要一致。另备匹配版本的 Runner helper、SonarQube 插件和 JRE，定期同步 `trivy-db:2` 和 `trivy-java-db:1` 并记录时间。控制器按 Trivy 主漏洞库的上游发布时间校验，默认超过 48 小时停发。Java 索引另行监测。

**手动配置**　在干净副本中按[站点配置样例](../code/intranet/site.example.json)操作。

1. 将 `ci-templates`、`demo-projects`、`release-management/bridge/supply.py` 和镜像清单的 `ccr.example.invalid/platform` 改为内网前缀。保留摘要。项目应用镜像另设 CCR 路径。
2. Java 在 `ci-settings.xml` 配 Maven 全量镜像。Node 和前端同时改 `verify.sh` 与锁文件地址，保留 integrity。Python 改索引，保留 wheel 和哈希校验。Go 改 GOPROXY 和 GOSUMDB 地址，保留原校验身份并禁用 direct。
3. 统一 LF 换行。逐个服务运行 `sha256sum verify.sh Dockerfile Dockerfile.dockerignore`。Java 另查 ci-settings.xml，前端另查 nginx.conf。运维复核后更新语言模板中 verify 和 package 的 `PINNED`。供应商流水线不能自行生成期望值。

**自动生成内网副本（可选）**　从原始副本生成新目录。工具不推送、不联网，也不配置集群或凭据。

```bash
cd cicd-1122/code
python3 tools/intranet.py
mkdir -m 700 ../../private-lab
cp intranet/site.example.json ../../private-lab/site.json
# 在内网编辑 ../../private-lab/site.json 并复核
python3 tools/intranet.py --site ../../private-lab/site.json --out ../../private-lab/deploy
```

站点配置中的 `hosts` 只填获批的内网主机名和可选端口，各软件源必须在名单内。保留示例路径的末尾斜杠规则。离线工具成功表示替换和校验完成，仍需验证每个源的实际连通性。

只在本项目开放必要的 CI_JOB_TOKEN 权限，禁用作业令牌推送。不要把签名、发布或云端凭据配在业务组。在 Runner 配好 `helper_image`、镜像白名单和可信 CA。构建、扫描、节点拉取分别只读，应用镜像写权单独授予上传任务。执行器、容器和节点默认禁止公网，检查代理、DNS、缓存、对象存储重定向和备用源。BuildKit 断网只约束 Dockerfile 的 RUN。

以工具生成的 Go 副本为例，在隔离的 Linux amd64 主机准备模板指定的 Go、Docker BuildKit 和 curl。下面的提交号仅用于本地演练。

```bash
cd private-lab/deploy/demo-projects/go-api
export CI_COMMIT_SHA=9068e33ddf3e8b9763413e95149407ca35ff157b
sh verify.sh
sh ../../../../cicd-1122/code/tests/container.sh
```

在专用的空缓存、无公网环境运行后应看到 `SMOKE PASSED`。缺少内网依赖时应失败。其他服务按各自[语言模板](../code/ci-templates/)验证。

## GitLab 项目与权限

GitHub 上的两个仓库用于分发代码和手册。内网按权限分成五类 GitLab 项目。供应商能修改程序，模板、审批记录、控制程序和部署目标各有独立的写入范围。这里的项目路径都相对于 `delivery-lab/`。

按自建 GitLab Premium 18.4+ 设计。CE 未验证等效审批控制，暂不开启执行器。在私有组 `delivery-lab` 创建下列项目，复制内网副本的目录内容。

| 项目 | 复制与配置 |
|---|---|
| `applications/project-a/go-api` | 从[五个示例](../code/demo-projects/)选 go-api。在 Issues 中创建 `release` 标签（Label），供应商为 Developer，只能通过 MR 合并 main |
| `platform/ci-templates` | 复制 [ci-templates](../code/ci-templates/)，为模板提交创建并保护 `lab-v0.12` 版本标签（Git Tag），禁止覆盖。供应商只读。同类服务可共用语言模板 |
| `releases/project-a/requests` | [requests.yml](../code/release-management/bridge/requests.yml) 作根目录 .gitlab-ci.yml。仅机器人创建 `release/*` 分支并合并 main。使用 Merge commit，关闭压缩提交、合并结果流水线和自动删除源分支 |
| 自建私有控制项目，如 `platform/release-go-api` | 复制 [release-management](../code/release-management/)，另复制 [control.yml](../code/release-management/bridge/control.yml) 为根目录 .gitlab-ci.yml。只允许部门管理员维护 |
| `platform/gitops` | 把部署仓库 code 下的 components、projects 和 .gitignore 放在内部仓库根目录。初始没有 target.yaml，仅受控身份可快进写入 |

1. 在 Members 检查继承权限。保护主干，禁强推和变量覆盖。业务及审批项目开启 **Pipelines must succeed**。
2. 业务项目 Settings → CI/CD → General pipelines 指定 `go-api.yml@delivery-lab/platform/ci-templates:lab-v0.12`，用 CI Lint 检查 MR 和主干展开的[五个阶段](../code/ci-templates/common.yml)。来自供应商外部仓库的代码同样重跑。
3. 在 `requests` 的 Merge request approvals 设置 `project-a-production`，仅覆盖 main，由内部 PM 或替补中的一人批准。禁用作者自批、提交人批准及单个 MR 覆盖审批规则，新提交重置审批。用试点账号验证供应商无法绕过检查、改模板、合并生产单或写入 GitOps。
4. PM 在对应审批项目、供应商在业务项目都须为有效的 Developer 或更高角色。分别用供应商、PM、机器人账号测试权限。PM 只需批准，合并由机器人完成。检查保护规则叠加后的实际权限，特别是继承自上级组的授权。
5. 测试审批项目只运行普通 MR 流水线，提交号与 MR 源提交相同。多个服务共用同一审批项目时，试点先按顺序处理。等待审批期间 `requests/main` 如果被其他申请推进，原申请将因基线变化而暂停，需要核对后重新申请。

**版本与标签约定**　文档版本 `v0.13-lab`、模板项目的 Git 标签 `lab-v0.12` 和业务 Issue 标签 `release` 各有用途。本次未修改公共语言模板，沿用其受保护标签。升级控制端时同时更新 `control.yml`、审批项目的 `requests.yml`、准入服务和对应版本的 GitOps 工具。业务项目的外部 CI 配置路径须与登记文件中 `ci_config_path` 完全一致。

## 执行身份与服务登记

在 Settings → CI/CD → Runners 按项目注册。控制项目只用受保护的专用 Runner，每次干净检出，禁用无标签作业。标签负责调度，权限靠独立身份和网络隔离。凭据按作业注入，不写入 Git、URL 或可覆盖的变量。

| Runner | 任务与最小权限 |
|---|---|
| `lab-build` | 临时环境执行供应商构建和扫描，使用非特权 BuildKit，禁止挂载宿主 Docker 接口 |
| `lab-analysis` | 仅分析作业使用 SONAR_HOST_URL 和项目级短期 SONAR_TOKEN。两类业务 Runner 都不能访问生产 |
| `lab-regression` | 在 requests 检查申请格式，无部署权限 |
| `pilot-quarantine` | 用 SOURCE_READ 和 SONAR_READ 读取作业、受限制品及质量记录，用 Trivy、crane 独立复核。`rollback-scan` 只需只读拉取本服务的 CCR 镜像并访问内网漏洞库，不分发源码、审批、签名或部署凭据 |
| `pilot-upload` | 校验交接记录，用 crane 上传并回读候选区，无签名权 |
| `pilot-sign` | 比较复扫和上传记录，使用 Notation 签名服务，另用 crane 读取摘要，只给对应仓库签名写权 |
| `pilot-controller` | 单台 Linux 主机运行控制任务。用 SOURCE_READ 和 SONAR_READ 读取源码与质量结果，用 REQUESTS_BOT 处理申请，另配受限 Git、Argo CD、kubectl 身份，无签名私钥 |

**控制项目回滚权限**　只允许部门运维在受保护的 `main` 手动运行回滚。发起人须为控制项目有效 Maintainer 或更高角色，且不在供应商、机器人名单内。平台检查流水线来源、操作者和提交号与当前主干是否一致。

给 `pilot-controller` 的 `rollback-source`、`rollback-request` 和 `rollback` 作业配置 `SOURCE_READ`、`REQUESTS_BOT` 和控制项目只读令牌 `CONTROL_READ`。后者须能读取 `/pipelines/:id`、`/repository/branches/main` 和 `/members/all/:uid`。按作业分配所需的 GitOps、集群、验签及报告读取权限。写生产目标和同步仅在回滚执行时授权。回滚申请与执行不建定时任务。

每个服务单独绑定控制项目（control_id）、受保护执行身份和私有状态目录，禁止混用 Runner 注册。项目内可共用审批库，全部项目共用一个 GitOps 仓库。升级旧版本时先停调度、清查在途单，保留旧库供审计，在空目录重新验证 STG。新库没有旧版发布证据，首个生产版本无法通过本流程回滚，须先准备独立撤场方案。

按[配置样例](../code/release-management/bridge/config.example.json)准备只读 `/etc/delivery/service.json`。填实际地址、服务、项目数字 ID、机器人 ID、Runner ID、供应商和 PM 名单，各控制 Runner 使用同一配置，初始保持 `enabled=false`。确保 GitLab 制品下载无需跳转。控制机安装 Python、PyYAML、Git、Kustomize、kubectl、argocd、crane 和 Notation。用执行账号建立本地状态目录 `/var/lib/delivery`，权限 0700。

### 审核登记文件

| 填写项 | 如何核对 |
|---|---|
| `project`、`service` | 小写字母开头，后续用小写字母、数字或短横线，结尾不能是短横线。各最多 30 个字符，组合名 `项目-prd-服务` 不超过 63 个字符 |
| `source_id`、`requests_id`、`control_id` | 分别取业务、审批和控制项目的数字 ID，三者必须不同。业务及控制项目按服务独立 |
| `build_runners`、`analysis_runners` | 填 GitLab 登记的 Runner 数字 ID，两组不能重叠。凭据仅交给对应作业 |
| `supplier_ids`、`pm_ids`、`bot_id`、`rule` | 填实际人员和机器人数字 ID，名单相互隔离。审批规则名与 GitLab 一致 |
| `gitlab`、`gitops`、`sonar` | 使用受信的内网 HTTPS 地址。按本章目录，GitOps 地址应以 `/delivery-lab/platform/gitops.git` 结尾，与 Argo CD 完全相同。禁用凭据嵌入和跳转 |
| `registry` | 填项目 CCR 的主机和仓库前缀，无协议、无末尾斜杠。程序会追加服务名 |
| `clusters`、`namespaces` | 集群名与 Argo CD 登记一致。命名空间每个服务每个环境独占，最长 48 字符。不能把示例中的 `project-a-prd` 分配给第二个服务 |
| `policy_revision` | 部门审核通过的策略版本。配置变化会影响证据匹配，先清点在途申请 |
| `max_age_seconds`、`security.db_max_age_seconds` | 示例为候选核验后 24 小时、主漏洞库发布后 48 小时。两者及额外检查的有效期都要覆盖申请的最晚启动时刻 |

配置只接受规定字段，保留 `stg` 和 `prd` 两个环境。示例中的 `.invalid` 主机和占位值不能直接运行。完整检查逻辑在 [settings.py](../code/release-management/bridge/settings.py)。

### 上传和签名

项目 PLF 的 CCR 应支持签名读写和不可覆盖的候选标签。试点仅使用 linux/amd64 单平台镜像。按[验签策略](../code/release-management/bridge/trustpolicy.example.json)限定单个仓库、内部 CA 和签名证书主体，使用 strict。配置同步填写 `registry`、`notation_store`、`notation_identity` 和密钥别名 `signing_key`。

用三个独立的试点账号分别给签名端、控制端和准入端导入信任策略。仅签名端有私钥使用权。用已签名的内网镜像完整地址（含摘要）设置 IMAGE_BY_DIGEST。

```bash
notation cert add --type ca --store project-a-lab /etc/delivery/signing-ca.crt
notation policy import /etc/delivery/trustpolicy.json
notation policy show
notation verify "$IMAGE_BY_DIGEST"
```

未签名、错误身份和已撤销证书均应失败。CCR 不兼容或无法验证时保持停发。

### 接入安全供应商或内部检查

默认 `builtin` 保留 Trivy 和 SonarQube。接入时按[示例](../code/release-management/bridge/security.example.json)替换配置中的 `security`，将 `gateway` 指向部门管理的内网 HTTPS 服务。候选包检查选 `candidate`，STG 验收后、申请生产前的检查选 `release`。

扫描任务由安全平台执行，网关验证报告来源并按[接口约定](../code/release-management/bridge/security.py)提供查询。仅向复扫、控制和准入进程分别注入只读 `SECURITY_READ`。每次按项目、提交、流水线、镜像和策略查验，生产前另核对测试快照。网关和厂商适配需内网实施，缺报告时不能放行。

额外任务的 `candidate` 结果必须在镜像上传前就绪。安全平台须能从授权的内网制品渠道获取待检包。若工具只支持从正式 CCR 拉取，须调整制品接入方式并验证后再启用。上线前用缺报告、错版本、过期和接口不可达四种情况验证阻断。

## 历史项目双镜像接入

**适用条件**　服务在运行时读取镜像内的普通数据文件，STG 与 PRD 只需文件内容不同。默认五个示例均走模式 A，`service.json` 无 `legacy` 字段。模式 B 由运维登记，不能由业务流水线或申请人启用。

### 手工登记

1. 运维与供应商逐个确认文件含义、实际读取位置及差异。禁止使用口令、令牌、证书私钥、脚本或可执行配置。原 STG 层仍可从生产镜像读取。程序校验内容摘要与文件属性，文件是否包含敏感信息、是否改变业务行为须人工审查。
2. 在隔离区对批准的两份文件执行 `sha256sum`，按原始字节登记，含换行。将 [legacy.example.json](../code/release-management/bridge/legacy.example.json) 的整个对象作为 `service.json` 顶层 `legacy` 的值，替换 `files` 内的 `path`、`stg_sha256`、`prd_sha256`。每个路径的两份摘要必须不同。
3. 业务构建只提供带 STG 文件的镜像。在 `pilot-quarantine` 的 `collect` 任务中，将私有生产配置目录只读挂载到 `/etc/delivery/legacy`。例如镜像中 `/app/config.json` 对应 `/etc/delivery/legacy/app/config.json`。不得挂载到供应商的构建环境。控制端和准入端使用同一份登记，无须挂载配置原文。
4. 按[安全服务接入](#接入安全供应商或内部检查)启用 `security.mode=integrated`。保留部门要求的任务，在 `security.tasks` 中增加 `{"name":"isolated-production-test","phase":"release","provider":"internal","max_age_seconds":86400}`，按合同替换提供方标识和有效期。未接入隔离测试无法启用模式 B。
5. 更新 `policy_revision` 并按本章准入步骤验证全量登记。在 GitLab 预留两份镜像及报告的制品空间。CCR 对 `candidate-<流水线编号>` 和 `candidate-<流水线编号>-prd` 都禁止覆盖，按摘要保留历史包及签名。再次运行 `stage`，核对两份摘要、扫描、SBOM、签名、STG 快照及报告。更换登记后不得复用旧证据。

[配置层校验](../code/release-management/bridge/pair.py)接受 1 至 16 个路径，每个最多 100 个字符。文件须在 `/app`、`/opt`、`/srv`、`/workspace`、`/config`、`/etc/app`、`/usr/src/app` 或 `/usr/share/nginx/html` 下，扩展名为 `json`、`yaml`、`yml`、`ini`、`properties` 或 `toml`。每份为非空 UTF-8 文本，最大 1 MiB。原配置在 STG 镜像各层中只能出现一次，须为容器用户 `10001:10001` 可读的不可执行常规文件。不接受链接、路径遮蔽或删除后重建。

### 生产包隔离测试

由部门或受托安全平台在 STG 技术验证后，按**生产摘要**拉取镜像，在无真实生产凭据、无真实数据、无法连接生产端点的隔离环境中验证启动、配置读取和业务路径。保留原始报告。控制器负责查验结果，仓库不提供测试环境、网关或厂商执行程序。

网关按 `GET {gateway}/v1/results/{source_id}/{pipeline}/{phase}/{task}/{digest_hex}` 返回 `security/v1`，最后一段不含 `sha256:` 前缀。生产包的 `subject.digest` 为生产摘要，`subject.stg_digest` 为测试摘要，并绑定同一次 STG 的 `stg_snapshot`、`stg_revision`、`stg_cluster` 以及项目、服务、业务提交、流水线、策略版本。完整字段见 [security.py](../code/release-management/bridge/security.py)。报告须在 STG 验证完成后生成并覆盖申请时段。验证缺报告、摘要不符、报告过期或审批后报告变化均不能发布。

### 可选的 Go 示例

标准 go-api 从环境变量读取参数。可从已审核的内网副本生成独立的文件配置示例和对应模板。输出目录必须不存在。

```bash
python3 cicd-1122/code/tools/legacy_demo.py --source private-lab/deploy --out private-lab/legacy-demo
printf '%s\n' '{"environment":"stg"}' | sha256sum
printf '%s\n' '{"environment":"prd"}' | sha256sum
```

[生成工具](../code/tools/legacy_demo.py)调整 `demo-projects/go-api` 和 `ci-templates` 的校验值。示例构建将第一行 JSON 及一个 LF 写入 `/app/config.json`。运维按上方挂载规则准备第二行 JSON 及一个 LF。核对两份摘要与示例登记一致。生成工具不写入生产配置。

在独立的隔离试点中使用生成的业务副本，将生成的模板放到 `delivery-lab/platform/ci-templates-legacy` 并保护标签。将业务项目外部 CI 路径和登记中的 `ci_config_path` 同时设为 `go-api.yml@delivery-lab/platform/ci-templates-legacy:lab-v0.12`。不得覆盖原有模板标签或共用现有服务的状态目录。

## 接入集群

按运维登记的 project、service、clusters 和 namespaces 确定部署范围，每个服务在两个环境各用独立命名空间。以下按仓库中已存在的 go-api 生成管理配置，保留原有服务目录。输出目录须在仓库外且尚不存在。为 `--bootstrap-out` 指定不含 `..` 和符号链接的绝对路径，否则可能出现 `unsafe output path`。

```bash
cd gitops/code
python3 tools/init.py --bootstrap-only --config /etc/delivery/service.json --bootstrap-out /private/new-profile
```

核对输出目录中 `stg/` 与 `prd/` 各自的 `project.yaml` 和 `applications.yaml`，以及 `admission/rbac.yaml`，共五份文件。命令只生成文件，不连接集群。

**增加新服务**　使用新登记文件和新的输出目录，去掉 `--bootstrap-only`。前端加 `--web`。工具会创建代码目录，提交前审查差异并渲染两个环境。

**手动接入**　建目录时按[示例](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/projects/project-a)复制 base 和 overlay，修改名称、命名空间、资源、端口、探针与配置，不复制 target.yaml 或 snapshots。只将服务输入加入内部 GitOps 仓库。手工配置 Argo CD 时，参照下方示例逐项替换仓库、项目、服务、集群、命名空间和身份。核对后再应用。

### 将 Argo CD 限定到指定目标

1. 将审核过的 `gitops/code/tools` 和内网版 `release-management` 只读放到控制机 `/opt/delivery/` 下。测试和模拟生产各用一套 Argo CD，分别登记 `cluster-a-stg`、`cluster-a-prd` 和命名空间 `project-a-stg`、`project-a-prd`。节点只读项目 CCR。不打通项目间业务网络。是否集中到运维 PLF，等验证跨账号权限和故障影响后再定。
2. 赋予 Argo CD 仓库只读权。检查生成目录中两套 project.yaml 和 applications.yaml 的仓库、目标及路径。静态 [bootstrap 示例](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/bootstrap/cloud-a)只匹配 go-api。先导入项目，再导入应用生成规则，禁止递归应用整个目录。
3. STG 自动同步并自愈。PRD 关闭自动同步、清理和自愈。只允许执行身份对指定应用 get 和 sync，禁止修改定义、覆盖目标或自行回退。分目录不能隔离 Git 写权限，保护共享主干并审计每次写入范围。旧的不可变 ConfigMap 保留供恢复，确认没有引用后按变更流程清理。
4. 在配置中填写 `management`（只读各自的 Application）、`contexts`（只读业务资源）和 `argo_server`（对应模拟生产实例）。为两个环境配置 `smoke` 内网 HTTPS 地址，禁止跳转。`/healthz` 应返回 ok，`/version` 应返回本次完整业务提交号。

**网络范围**　只给相应执行身份开通 GitLab、CCR、质量平台和必要的管理接口。控制机需能分别读取两套集群和管理面的状态。无需让两个业务项目互通。Runner 部署位置、集中管理模式和火山云接入方式待网络、授权及故障范围评估后确定。

## 模拟生产准入

[准入服务](../code/release-management/bridge/admission.py)在受保护资源写入前复核身份、申请、目标和执行时段。准入网关不可用时，受保护的写入会失败。先验证网络、证书和应急处置能力。

**未提供独立空白集群时，仅允许离线演练。** 以下由集群管理员操作，调度保持关闭。确认 Kubernetes 1.30+ 支持 matchConditions，云控制面可访问内网准入网关。

1. 以下以 go-api 为例。模拟 PRD 业务集群预建 project-a-prd、argocd 和 delivery-system，业务命名空间启用 restricted。生成的 [RBAC](https://github.com/1056604657/gitops/blob/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/bootstrap/cloud-a/admission/rbac.yaml) 提供同步身份 project-a-prd-sync 和只读身份 project-a-prd-read。确认试点身份不再继承管理员权限。其他服务使用各自生成的身份。
2. 由内部 CA 签发域名匹配的证书。只允许 API Server 访问准入网关，后端也验签，禁止公网、明文和缓存批准结果。填入 `admission_url`（路径 /validate）、`sha256sum /etc/delivery/admission-ca.pem` 计算的完整 PEM 文件摘要和 `argo_prd_user`。
3. 调度保持关闭。复核配置、更新 `policy_revision` 后，仅在隔离测试副本设 `enabled=true`。在发布模块目录对全量登记执行 `python3 bridge/settings.py /private/services/*.json`，排除身份、镜像仓库或集群范围冲突。分发各自配置到对应授权进程。变更规则后重测 STG 并重新申请。在两仓的共同父目录打开受控终端，生成注册文件。

```bash
set -eu
umask 077
cd gitops/code
PRIVATE_DIR=$(mktemp -d)
python3 tools/registration.py --config /etc/delivery/service.json \
  --ca /etc/delivery/admission-ca.pem > "$PRIVATE_DIR/gate.json"
```

4. 在同一控制机隔离运行准入进程，挂载只读代码、配置和状态目录，共用同一本地数据库及文件锁。禁用 NFS 和双写。仅注入 SOURCE_READ、REQUESTS_READ、只读 CCR、验签配置、TLS 凭据及启用额外检查时的只读安全令牌，不给机器人或签名权限。在独立终端启动，网关转发到下列回环端口。

```bash
cd /opt/delivery/release-management
python3 bridge/admission.py --config /etc/delivery/service.json \
  --state /var/lib/delivery --cert /etc/delivery/tls.crt \
  --key /etc/delivery/tls.key --listen 127.0.0.1 --port 8443
```

5. 回到生成注册文件的终端。确认 `LAB_CONTEXT` 指向空白模拟集群，对照试点登记表核对 API 地址和 `kube-system` 的 UID。注册应精确匹配 project-a-prd，失败拒绝（Fail），超时 20 秒。审核系统控制器例外及全部身份，先做服务端预检。

```bash
set -eu
: "${LAB_CONTEXT:?请先指定隔离集群上下文}"
: "${PRIVATE_DIR:?请先生成注册文件}"
kubectl --context "$LAB_CONTEXT" cluster-info
kubectl --context "$LAB_CONTEXT" get namespace kube-system -o jsonpath='{.metadata.uid}{"\n"}'
# 与登记表不一致时停止
kubectl --context "$LAB_CONTEXT" apply --dry-run=server -f "$PRIVATE_DIR/gate.json"
kubectl --context "$LAB_CONTEXT" apply --dry-run=server -f /private/new-profile/admission/rbac.yaml
```

6. **以下命令会修改集群。** 预检和审核均通过后，在同一终端先注册检查，再授权同步。

```bash
kubectl --context "$LAB_CONTEXT" apply -f "$PRIVATE_DIR/gate.json"
kubectl --context "$LAB_CONTEXT" apply -f /private/new-profile/admission/rbac.yaml
kubectl --context "$LAB_CONTEXT" get validatingwebhookconfiguration project-a-prd-gate -o yaml
```

先用受限同步身份在无申请时预检 ConfigMap。确认准入服务明确拒绝，日志请求 UID 一致。仅有 RBAC 拒绝无法证明请求到达准入服务。撤场时先撤销写权、核对在途操作，再按变更流程清理。

**接通前复核**　确认 Argo CD 实际用的是该服务的受限同步身份，控制器用的是对应只读身份。生成 RBAC 文件本身不会替换 Argo CD 现有凭据。保存有效权限、证书到期日、规则版本、拒绝记录及值守人。任何一项不确定，保持调度关闭。

[运行维护与试点验收](07-operations.md)
