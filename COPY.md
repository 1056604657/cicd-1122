# 发版操作与试点搭建

[返回方案](README.md)　·　[下载 CI 与示例](https://github.com/1056604657/cicd-1122/archive/refs/heads/main.zip)　·　[下载 GitOps](https://github.com/1056604657/gitops/archive/refs/heads/main.zip)

**日常发版看第一项。** 自己动手先做离线演练。其余步骤仅供运维在隔离环境搭建，文中的 PRD 均为模拟生产。禁止接入真实生产账号、数据和网络。

## 日常操作

<details>
<summary><strong>供应商和 PM　从测试到结单</strong></summary>

1. **供应商合并。** 在公司 GitLab 提 MR，通过检查后合入 `main`。记下主干流水线编号，例如 912。等待 STG 部署成功，核对版本并验收关键功能，保存结果。
2. **供应商提单。** 在本服务项目新建 Issue，加 `release` 标签。把[申请样例](code/release-management/bridge/request.example.json)的 JSON 原文填入描述，不加代码围栏或额外字段。按下表修改。
3. **PM 审批。** 在内部 `requests` 项目打开机器人创建的 MR，查看 Changes。核对申请人、验收原件、服务、集群、时段、原版本、镜像摘要、配置差异及恢复办法。确认后点一次 **Approve**。机器人负责合并和同步。
4. **双方验收。** 控制器记录 `completed` 后，供应商复测关键业务。PM 在原单记录实测结果、版本及时间，关联审批 MR 后结单。异常立即联系运维停发。

| 申请字段 | 怎么填 |
|---|---|
| `pipeline`、`scope` | 已通过 STG 验收的主干流水线数字 ID，范围固定为 `application-only` |
| `kind`、`urgency` | 计划发布填 `Normal Release`，紧急原因留空。临时发布填 `Special Release` 并说明延迟后果 |
| `purpose`、`impact`、`acceptance` | 写明目的和影响，引用包含风险、恢复版本、操作步骤和联系人的内部记录，附可核查的验收编号 |
| `start`、`last_start` | 开始时间和最晚启动时间，用 UTC。北京时间 20 点写成当天 `12:00:00Z`，注意跨日 |

**撤回**　关闭原 Issue，核对任务是否停止。不要修改原单或只关闭 MR。已发出的同步可能继续执行。变更版本或配置须重新申请。

**适用范围**　仅限单服务、同镜像、无数据库变更。涉及 SQL、跨服务、单独改配置或按环境重打包时，先按[发版规范](README.md#发版规范)单独评审。不得用普通应用单代替。

</details>

<details>
<summary><strong>运维　停发、核对和恢复</strong></summary>

暂停调度。在控制主机以授权账号执行。只停单个服务时将 `STOP` 换成 `STOP-go-api`。

```bash
touch /var/lib/delivery/STOP
sqlite3 -readonly /var/lib/delivery/delivery.db 'SELECT seq,stamp,id,phase,sent FROM events ORDER BY seq DESC LIMIT 20;'
```

1. 核对原单、状态库、GitOps 指针、Argo CD 操作队列和同步历史，再查各 Pod 镜像、健康接口及业务指标。超时不代表没有执行。
2. 仅当 `syncing` 或 `observing` 中断，且现场已达到批准目标时，从受控的 `/opt/delivery/release-management/` 下执行以下命令。把 7 换成业务 Issue 的项目内编号。此命令只核对并更新本地记录。

```bash
python3 bridge/controller.py reconcile --issue 7 --config /etc/delivery/service.json --tools /opt/delivery/tools --state /var/lib/delivery
```

3. 若只成功一部分或状态未知，继续停发。按批准的预案核对旧快照与数据兼容性，必要时重新申请。只恢复本服务，复查副本、版本和业务。首次发布没有旧快照，须事先约定如何撤场。
4. 保留事件、审批和现场证据。确认无在途动作且复验通过后，由停发人解除标记并恢复调度。禁止回退整个共享仓库、清空状态库或关闭准入来解锁。

</details>

## 离线演练

<details>
<summary><strong>本地运行检查，对比测试和生产清单</strong></summary>

上方 ZIP 跟随主分支。复现 v0.12-lab 请核对[固定 CI 代码](https://github.com/1056604657/cicd-1122/tree/e7e8716d601d7e7debd96acc61a8712cf96f3e49/code)和[固定部署代码](https://github.com/1056604657/gitops/tree/543bb56fab41a4eea929208ee9ff9a913148ab5c/code)。通过获准渠道带入内网，保留隐藏文件和锁文件。真实配置、凭据与测试数据不得回传 GitHub。

解压为同级目录 `cicd-1122` 和 `gitops`。在 Linux 准备 Git 2.30+、Python 3.12、Kustomize 5.7.1、OpenSSL 3 和已核验的离线 wheel。每组命令从两仓共同父目录开始，除非另有说明。

```bash
python3 -m venv .lab
. .lab/bin/activate
python -m pip --disable-pip-version-check install --no-index --find-links=/opt/wheels PyYAML==6.0.3
kustomize version
sh cicd-1122/code/tools/check.sh gitops/code
```

检查会在本机回环地址临时监听，外部系统由测试程序模拟。应看到测试通过、10 组清单校验和两次发布历史。可单独演练临时发布失败与恢复，DBA 回执为模拟数据。

```bash
python3 cicd-1122/code/release-management/rehearse.py gitops/code --service go-api --special --sql --failure
```

```bash
cd gitops/code
kustomize build projects/project-a/go-api/stg/cluster-a-stg/overlay
kustomize build projects/project-a/go-api/prd/cluster-a-prd/overlay
```

对比命名空间、配置和副本数。STG 一份，PRD 两份。这里的镜像是占位符，禁止直接部署。需要校验资源格式时另用离线 kubeconform 和匹配集群版本的 schema，普通渲染不包含这一步。

</details>

## 运维首次搭建

<details>
<summary><strong>1　准备内网依赖，验证一个服务能断网构建</strong></summary>

按[镜像清单](code/intranet/images.json)原样同步镜像和摘要。另备匹配版本的 Runner helper、SonarQube 插件和 JRE，定期同步 `trivy-db:2` 和 `trivy-java-db:1` 并记录时间。控制器按 Trivy 主漏洞库的上游发布时间校验，默认超过 48 小时停发。Java 索引另行监测。

**手动配置**　在干净副本中按[站点样例](code/intranet/site.example.json)操作。

1. 将 `ci-templates`、`demo-projects`、`release-management/bridge/supply.py` 和镜像清单的 `ccr.example.invalid/platform` 改为内网前缀。保留摘要。项目应用镜像另设 CCR 路径。
2. Java 在 `ci-settings.xml` 配 Maven 全量镜像。Node 和前端同时改 `verify.sh` 与锁文件地址，保留 integrity。Python 改索引，保留 wheel 和哈希校验。Go 改 GOPROXY 和 GOSUMDB 地址，保留原校验身份并禁用 direct。
3. 统一 LF 换行。逐个服务运行 `sha256sum verify.sh Dockerfile Dockerfile.dockerignore`。Java 另查 ci-settings.xml，前端另查 nginx.conf。运维复核后更新语言模板中 verify 和 package 的 `PINNED`。供应商流水线不能自行生成期望值。

**也可用工具代替以上三步**　从原始副本生成新目录。工具不推送、不联网，也不配置集群或凭据。

```bash
cd cicd-1122/code
python3 tools/intranet.py
mkdir -m 700 ../../private-lab
cp intranet/site.example.json ../../private-lab/site.json
# 在内网编辑 ../../private-lab/site.json 并复核
python3 tools/intranet.py --site ../../private-lab/site.json --out ../../private-lab/deploy
```

只在本项目开放必要的 CI_JOB_TOKEN 权限，禁用作业令牌推送。不要把签名、发布或云端凭据配在业务组。在 Runner 配好 `helper_image`、镜像白名单和可信 CA。构建、扫描、节点拉取分别只读，应用镜像写权单独授予上传任务。执行器、容器和节点默认禁止公网，检查代理、DNS、缓存、对象存储重定向和备用源。BuildKit 断网只约束 Dockerfile 的 RUN。

以工具生成的 Go 副本为例，在隔离的 Linux amd64 主机准备模板指定的 Go、Docker BuildKit 和 curl。下面的提交号仅用于本地演练。

```bash
cd private-lab/deploy/demo-projects/go-api
export CI_COMMIT_SHA=e7e8716d601d7e7debd96acc61a8712cf96f3e49
sh verify.sh
sh ../../../../cicd-1122/code/tests/container.sh
```

在专用的空缓存、无公网环境运行后应看到 `SMOKE PASSED`。缺少内网依赖时应失败。其他服务按各自[语言模板](code/ci-templates/)验证。

</details>

<details>
<summary><strong>2　建立 GitLab 项目，让供应商只能发布测试版本</strong></summary>

按自建 GitLab Premium 18.4+ 设计。CE 未验证等效审批控制，暂不开启执行器。在私有组 `delivery-lab` 创建下列项目，复制内网副本的目录内容。

| 项目 | 复制与配置 |
|---|---|
| `applications/project-a/go-api` | 从[五个示例](code/demo-projects/)选 go-api。创建 release 标签，供应商为 Developer，只能通过 MR 合并 main |
| `platform/ci-templates` | 复制 [ci-templates](code/ci-templates/)，保护 lab-v0.12 标签，禁止覆盖。供应商只读。同类服务可共用语言模板 |
| `releases/project-a/requests` | [requests.yml](code/release-management/bridge/requests.yml) 作根目录 .gitlab-ci.yml。仅机器人创建 release/* 分支并合并 main。普通合并，关闭压缩提交和自动删除源分支 |
| 自建私有控制项目，如 `platform/release-go-api` | 复制 [release-management](code/release-management/)，另复制 [control.yml](code/release-management/bridge/control.yml) 为根目录 .gitlab-ci.yml。只允许部门管理员维护 |
| `platform/gitops` | 把部署仓库 code 下的 components、projects 和 .gitignore 放在内部仓库根目录。初始没有 target.yaml，仅受控身份可快进写入 |

1. 在 Members 检查继承权限。保护主干，禁强推和变量覆盖。业务及审批项目开启 **Pipelines must succeed**。
2. 业务项目 Settings → CI/CD → General pipelines 指定 `go-api.yml@delivery-lab/platform/ci-templates:lab-v0.12`，用 CI Lint 检查 MR 和主干展开的[五个阶段](code/ci-templates/common.yml)。来自供应商外部仓库的代码同样重跑。
3. 在 requests 的 Merge request approvals 设置 `project-a-production`，仅覆盖 main，由内部 PM 或替补中的一人批准。禁止自批、提交人批准和改单条规则，新提交重置审批。实测供应商无法绕过检查、改模板、合并生产单或写入 GitOps。

</details>

<details>
<summary><strong>3　分开配置执行机器、凭据和镜像签名</strong></summary>

在 Settings → CI/CD → Runners 按项目注册。控制项目只用受保护的专用 Runner，每次干净检出，禁用无标签作业。标签负责调度，权限靠独立身份和网络隔离。凭据按作业注入，不写入 Git、URL 或可覆盖的变量。

| Runner | 任务与最小权限 |
|---|---|
| `lab-build` | 临时环境执行供应商构建和扫描，使用非特权 BuildKit，禁止挂载宿主 Docker 接口 |
| `lab-analysis` | 仅分析作业使用 SONAR_HOST_URL 和项目级短期 SONAR_TOKEN。两类业务 Runner 都不能访问生产 |
| `lab-regression` | 在 requests 检查申请格式，无部署权限 |
| `pilot-quarantine` | 用 SOURCE_READ 和 SONAR_READ 读取作业、受限制品及质量记录，用 Trivy、crane 独立复核 |
| `pilot-upload` | 校验交接记录，用 crane 上传并回读候选区，无签名权 |
| `pilot-sign` | 比较复扫和上传记录，使用 Notation 签名服务，另用 crane 读取摘要，只给对应仓库签名写权 |
| `pilot-controller` | 单台 Linux 主机运行控制任务。用 SOURCE_READ 和 SONAR_READ 读取源码与质量结果，用 REQUESTS_BOT 处理申请，另配受限 Git、Argo CD、kubectl 身份，无签名私钥 |

每个服务单独绑定控制项目（control_id）、受保护执行身份和私有状态目录，禁止混用 Runner 注册。项目内可共用审批库，全部项目共用一个 GitOps 仓库。升级旧版本时先停调度、清查在途单，保留旧库供审计，在空目录重新验证 STG。

按[配置样例](code/release-management/bridge/config.example.json)准备只读 `/etc/delivery/service.json`。填实际地址、服务、项目数字 ID、机器人 ID、Runner ID、供应商和 PM 名单，各控制 Runner 使用同一配置，初始保持 `enabled=false`。确保 GitLab 制品下载无需跳转。控制机安装 Python、PyYAML、Git、Kustomize、kubectl、argocd、crane 和 Notation。用执行账号建立本地状态目录 `/var/lib/delivery`，权限 0700。

项目 PLF 的 CCR 应支持签名读写和不可覆盖的候选标签。试点仅使用 linux/amd64 单平台镜像。按[验签策略](code/release-management/bridge/trustpolicy.example.json)限定单个仓库、内部 CA 和签名证书主体，使用 strict。配置同步填写 `registry`、`notation_store`、`notation_identity` 和密钥别名 `signing_key`。

用三个独立的试点账号分别给签名端、控制端和准入端导入信任策略。仅签名端有私钥使用权。用已签名的内网镜像完整地址（含摘要）设置 IMAGE_BY_DIGEST。

```bash
notation cert add --type ca --store project-a-lab /etc/delivery/signing-ca.crt
notation policy import /etc/delivery/trustpolicy.json
notation policy show
notation verify "$IMAGE_BY_DIGEST"
```

未签名、错误身份和已撤销证书均应失败。CCR 不兼容或无法验证时保持停发。

**增加安全供应商或内部检查**　默认 `builtin` 保留 Trivy 和 SonarQube。接入时按[示例](code/release-management/bridge/security.example.json)替换配置中的 `security`，将 `gateway` 指向部门管理的内网 HTTPS 服务。候选包检查选 `candidate`，STG 验收后、申请生产前的检查选 `release`。

扫描任务由安全平台执行，网关验证报告来源并按[接口约定](code/release-management/bridge/security.py)提供查询。仅向复扫、控制和准入进程分别注入只读 `SECURITY_READ`。每次按项目、提交、流水线、镜像和策略查验，生产前另核对测试快照。网关和厂商适配需内网实施，缺报告时不能放行。

</details>

<details>
<summary><strong>4　连接 GitOps、Argo CD 和两套隔离集群</strong></summary>

1. 按运维登记的 project、service、clusters 和 namespaces 确定部署范围，每个服务在两个环境各用独立命名空间。在 `gitops/code` 执行下列命令。新增前端加 `--web`，已有示例服务加 `--bootstrap-only`。输出目录须在仓库外且尚不存在。

```bash
python3 tools/init.py --config /etc/delivery/service.json --bootstrap-out /private/new-profile
```

手动建目录时按[示例](https://github.com/1056604657/gitops/tree/main/code/projects/project-a)复制 base 和 overlay，修改名称、命名空间、资源、端口、探针与配置，不复制 target.yaml 或 snapshots。只将服务输入加入内部 GitOps 仓库。

2. 将审核过的 `gitops/code/tools` 和内网版 `release-management` 只读放到控制机 `/opt/delivery/` 下。测试和模拟生产各用一套 Argo CD，分别登记 `cluster-a-stg`、`cluster-a-prd` 和命名空间 `project-a-stg`、`project-a-prd`。节点只读项目 CCR。不打通项目间业务网络。是否集中到运维 PLF，等验证跨账号权限和故障影响后再定。
3. 赋予 Argo CD 仓库只读权。检查生成目录中两套 project.yaml 和 applications.yaml 的仓库、目标及路径。静态 [bootstrap 示例](https://github.com/1056604657/gitops/tree/main/code/bootstrap/cloud-a)只匹配 go-api。先导入项目，再导入应用生成规则，禁止递归应用整个目录。
4. STG 自动同步并自愈。PRD 关闭自动同步、清理和自愈。只允许执行身份对指定应用 get 和 sync，禁止修改定义、覆盖目标或自行回退。分目录不能隔离 Git 写权限，保护共享主干并审计每次写入范围。旧的不可变 ConfigMap 保留供恢复，确认没有引用后按变更流程清理。
5. 在配置中填写 `management`（只读各自的 Application）、`contexts`（只读业务资源）和 `argo_server`（对应模拟生产实例）。为两个环境配置 `smoke` 内网 HTTPS 地址，禁止跳转。`/healthz` 应返回 ok，`/version` 应返回本次完整业务提交号。

</details>

<details>
<summary><strong>5　只在模拟生产安装集群写入检查</strong></summary>

**没有独立空白集群就停在离线演练。** 以下由集群管理员操作，调度保持关闭。确认 Kubernetes 1.30+ 支持 matchConditions，云控制面可访问内网准入网关。

1. 以下以 go-api 为例。模拟 PRD 业务集群预建 project-a-prd、argocd 和 delivery-system，业务命名空间启用 restricted。生成的 [RBAC](https://github.com/1056604657/gitops/blob/main/code/bootstrap/cloud-a/admission/rbac.yaml) 提供同步身份 project-a-prd-sync 和只读身份 project-a-prd-read。移除旧管理员绑定。其他服务使用各自生成的身份。
2. 由内部 CA 签发域名匹配的证书。只允许 API Server 访问准入网关，后端也验签，禁止公网、明文和缓存批准结果。填入 `admission_url`（路径 /validate）、`sha256sum /etc/delivery/admission-ca.pem` 计算的完整 PEM 文件摘要和 `argo_prd_user`。
3. 调度保持关闭。复核配置、更新 `policy_revision` 后，仅在隔离测试副本设 `enabled=true`。在发布模块目录对全量登记执行 `python3 bridge/settings.py /private/services/*.json`，排除身份、镜像仓库或集群范围冲突。分发各自配置到对应授权进程。变更规则后重测 STG 并重新申请。在 `gitops/code` 生成注册文件。

```bash
set -eu
umask 077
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

5. 回到生成注册文件的终端。确认 `LAB_CONTEXT` 指向空白模拟集群，核对集群唯一标识。注册应精确匹配 project-a-prd，失败拒绝（Fail），超时 20 秒。审核系统控制器例外及全部身份，先做服务端预检。

```bash
set -eu
: "${LAB_CONTEXT:?请先指定隔离集群上下文}"
: "${PRIVATE_DIR:?请先生成注册文件}"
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

</details>

<details>
<summary><strong>6　跑通首单，决定能否扩大试点</strong></summary>

用部门账号打开控制项目 **Run pipeline**，选择受保护的 main 和 `action`。首次按顺序手动执行。

| 动作 | 怎么确认 |
|---|---|
| `stage` | 复核最新主干流水线，上传、签名并切换 STG 快照。最新流水线失败时不倒发旧版。核对 Argo CD 修订、副本摘要和接口，再按本页第一项提单 |
| `tick` | 重复运行以推进申请。先生成 PRD 候选快照和审批 MR，生产指针不动。PM 批准并到时后再运行，检查指针切换、显式同步和验收。一次处理一张活动申请 |
| `notify` | 可选。默认关闭 Teams。仅将 TEAMS_WORKFLOW 指向获准的内网 HTTPS 转发服务，再启用 notifications。通知失败只重试通知 |

同步写入授权最长 120 秒，仍受申请时段和证据有效期限制。部署后观察默认另计 120 秒。两者用途不同。首单完成后再设置独立调度，按实例限制和复扫成本确定轮询频率。

| 现场演练 | 合格标准 |
|---|---|
| 无批准、换包、改启动命令、插入容器或跨项目写入 | 被拒且能找到对应证据。其他项目和 STG 不受影响 |
| 撤单、超时、证书错误、网关断开或停发 | 未获准的新写入被拒。查明是否已有操作生效 |
| 发布后副本异常、业务失败 | 可信控制器能重建原副本。按预案恢复服务并记录时间和业务结果 |

保存测试记录、独立审计证据与成本。单机状态库没有多机容灾，真实准入、服务恢复和控制面故障仍需验证。未通过前不接生产。

</details>
