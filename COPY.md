# 发布操作与代码下载

[返回提案](README.md)　·　[部署侧操作](https://github.com/1056604657/gitops/blob/main/COPY.md)

[CI 与示例 ZIP](https://github.com/1056604657/cicd-1122/archive/refs/heads/main.zip)　·　[部署 ZIP](https://github.com/1056604657/gitops/archive/refs/heads/main.zip)　·　[配套 CI 源码](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code)　·　[配套部署源码](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code)

ZIP 跟随主分支。复现 v0.11-lab 时核对上方固定版本，仅复制 `code/` 中对应模块，保留隐藏文件和锁文件。通过获准渠道带入内网，真实配置和密钥不得回传。

**只做本地演练，展开第 1 项即可。** 日常提单看第 6 项。第 2 至 5 项供运维首次搭建使用。试点仅限隔离环境，PRD 指模拟目标。

<details>
<summary><strong>1　下载后跑通本地演练</strong></summary>

使用 Linux、Git 2.30+、Python 3.12、PyYAML 6.0.3、Kustomize 5.7.1、OpenSSL 3。回归会在 127.0.0.1 临时监听随机端口以测试 HTTPS，不连接外部服务。安装源使用内部核准的镜像或离线包。检查工具来源和校验值。请从获准的中转端带入配套的两个固定版本 ZIP。解压后分别命名为 cicd-1122 和 gitops，在它们的父目录执行下列命令。提前将校验过的 PyYAML wheel 放在 /opt/wheels。

```bash
python3 -m venv .lab
. .lab/bin/activate
python -m pip --disable-pip-version-check install --no-index --find-links=/opt/wheels PyYAML==6.0.3
kustomize version
sh cicd-1122/code/tools/check.sh gitops/code
```

预期看到 29 项 CI 及发布规则测试、10 组渲染摘要、STG 写入范围和重复执行检查、1 项运行摘要、2 项准入注册与授权测试和 15 项跨仓库测试。两段 Git 历史分别展示计划发布成功和临时发布恢复。任何报错先停止，检查命令返回码。

测试在临时目录使用真实 Git 和 Kustomize，外部服务使用测试替身。可用以下命令单独演练临时发布与恢复。DBA 回执是模拟数据。

```bash
python3 cicd-1122/code/release-management/rehearse.py gitops/code --service go-api --special --sql --failure
```

</details>

<details>
<summary><strong>2　准备内网源，手动替换或生成配置</strong></summary>

先核对[基础镜像](code/intranet/images.json)与[站点参数](code/intranet/site.example.json)。公共依赖可由机房或运维账号统一备齐，必要时分发到各项目 PLF。应用镜像进入项目自己的 CCR。

- 导入全部工具和基础镜像，保留多架构索引与摘要。另备与 Runner 版本、架构匹配的 helper 镜像并设置 helper_image。内部 SonarQube 配齐 JRE 和插件。同步 trivy-db:2 和 trivy-java-db:1，登记摘要和时间。漏洞库过期的自动阻断仍待补齐。
- 在内网准备 Maven 插件与依赖、npm 包、PyPI wheels、Go 模块和签名校验库。默认拒绝公网出口，检查存储重定向、代理、缓存和 DNS。在隔离环境断开公网，从空缓存构建。再逐项移除依赖，验证构建会失败。构建网络限制只作用于 RUN。

1. 用获准的中转方式将上方两个配套版本带入内网。保留干净原件，在副本中修改。先核对 [site.example.json](code/intranet/site.example.json) 各字段和路径尾部斜线。
2. 替换 ci-templates、demo-projects、release-management/bridge/supply.py 和 intranet/images.json 内的 ccr.example.invalid/platform。只改内网前缀，保持镜像名和摘要。业务镜像用控制端 config.example.json 中单独的 registry 设置。
3. 在 Java 的 ci-settings.xml 配置 mirrorOf=*，将 Maven 指到内部聚合库。Node 和 Vue 同时改 verify.sh 与 package-lock.json 中的包地址，保留 integrity。Python 修改 verify.sh 的索引，保留哈希和仅 wheel 限制。Go 修改 GOPROXY 和 GOSUMDB 的 HTTPS 地址，保留 sum.golang.org 校验身份，不增加 direct。内部校验服务须能提供原始签名数据。XML 命名空间、npm 资助链接不代表下载请求。
4. 逐个服务目录运行 `sha256sum Dockerfile Dockerfile.dockerignore`，由运维复核差异，再更新相应 ci-templates/服务名.yml 中 PINNED 的两行。禁止在业务流水线内根据当前文件动态生成期望值。统一 LF 换行。按下方第 3 项设置强制外部模板，禁止供应商覆盖模板、Runner 和作业变量。
5. 配置 Runner 的 helper_image、默认镜像和 allowed_images，禁用不必要的 services。明确 Runner 拉取作业镜像、BuildKit 拉取基础镜像、Trivy 拉取数据库、CCE 节点拉取应用镜像四种身份。分别配置 CA 和最小只读权限。发布端独立持有应用仓写权限。不得关闭 TLS 校验。
6. Runner、执行容器、构建守护进程、扫描器与集群节点默认拒绝外部出口，按实际需要放行内部服务。检查对象存储重定向、代理、DNS、IPv6 和 CI 缓存。禁用不受控代理与继承的额外包源。Runner 镜像白名单不约束 Dockerfile 的 FROM。构建网络 none 只约束 RUN，测试和插件仍可能主动联网。

**可选工具**

工具可代替第 2 至 4 步的批量替换。仅在可信、干净的原始代码根目录运行，不读取生产凭据。先在仓库外建受限目录，按实际域名填写 hosts 和各路径。hosts 只做字符串检查，需自行核实内网解析和访问边界。

```bash
cd cicd-1122/code
python3 tools/intranet.py
mkdir -m 700 ../../private-lab
cp intranet/site.example.json ../../private-lab/site.json
# 在内网编辑 ../../private-lab/site.json 并复核
python3 tools/intranet.py --site ../../private-lab/site.json --out ../../private-lab/deploy
```

目标必须是新目录。审阅 deploy 里的文件，再按模块导入内网 GitLab。工具不会联网、推送、同步镜像或修改集群。它只生成模板、服务、发布模块和清单。控制端 GitLab、Sonar、业务仓、项目和集群参数仍须单独配置，其他 .invalid 地址不得直接启用。

</details>

<details>
<summary><strong>3　建 GitLab 项目并限制供应商权限</strong></summary>

试点按自建 Premium 18.4 以上版本准备。Free 版不能直接启用该执行器。管理员建私有根组 delivery-lab，下表路径相对于根组。复制的是已复核的内网副本。外部开发的代码也必须先导入公司 GitLab 并重新执行检查。

| 内部位置 | 复制内容和设置 |
|---|---|
| applications/project-a/go-api | 复制 code/demo-projects/go-api 内全部文件。在设置里强制外部 CI 入口，供应商 Developer，禁直推和强推 main。创建 release 标签，确认供应商可为本项目 Issue 添加该标签 |
| platform/ci-templates | 复制 code/ci-templates 内容，保护 lab-v0.11。令实际 ci_config_path 与配置完全一致，禁止业务用户覆盖项目设置 |
| releases/project-a/requests | 将 [requests.yml](code/release-management/bridge/requests.yml) 作为根 .gitlab-ci.yml。禁止业务人员写入，保护 main 和 release/*，仅指定机器人能创建申请分支和合并 main，禁强推。关闭 squash 和自动删除源分支，使用普通合并提交 |
| platform/release-control | 复制 code/release-management 的内容，保留 bridge 目录及同级 gate.py 和 handoff.py。另将 [control.yml](code/release-management/bridge/control.yml) 复制为根 .gitlab-ci.yml。只有部门授权管理员能维护，保护 main，禁止流水线变量覆盖。不要向供应商共享 |
| platform/gitops | 按部署侧操作页复制部署输入。共享一个内部私有仓库。控制任务用单独写入身份 |

在 requests 的审批设置中创建 project-a-production 规则，批准数 1，名单仅本项目内部 PM 和替补。要求有效流水线、重置新提交的批准，禁止自批、提交人批准及编辑单个 MR 的规则。审批规则只覆盖 main。取消机器人其他合并途径。使用受限测试账号验证权限。控制器还会检查真实申请人、审批人、成员状态、MR 唯一修订、差异和合并后的文件。仅一个项目同时有一张活动申请，旧申请未处理时后续单等待。

**GitLab 菜单**

1. Manage → Members 逐项目检查成员、继承权限及到期时间。供应商只能改本服务，能读受管模板。禁止其写入平台、申请库及 GitOps。
2. Settings → Repository → Branch rules 保护 main。业务项目允许供应商通过 MR 合并。Settings → Merge requests → Merge checks 开启流水线必须通过。仅在 requests 的 Merge request approvals 设置项目 PM 一人批准。
3. Settings → CI/CD → General pipelines 强制指定 `go-api.yml@delivery-lab/platform/ci-templates:lab-v0.11`。确认版本支持外部配置并禁止覆盖变量。用 Pipeline editor 验证最终展开的 MR 与默认分支配置。
4. 按第 4 项建 Runner。实测跳过扫描、改 Dockerfile 和未授权合并都应失败。供应商自带的测试脚本不能单独作为准入证据。

</details>

<details>
<summary><strong>4　复制服务模板，配置执行身份</strong></summary>

[CI 模板](code/ci-templates/)　·　[五类示例](code/demo-projects/)　·　[发布控制程序](code/release-management/bridge/)

从 private-lab/deploy/demo-projects/ 选一个服务，在干净的 Linux amd64 环境运行。Java 用 JDK 21 和 Maven 3.9，Go 用 1.27.5，前端和 Node 用 Node 22.12 以上，Python 用 3.12 并先激活单独的虚拟环境。从两个仓库的共同父目录执行以下命令，测试提交值只用于本地演练。

```bash
cd private-lab/deploy/demo-projects/go-api
export CI_COMMIT_SHA=c91caf425ab5ccf4edf6588f35de43c7fd605039
sh verify.sh
sh ../../../../cicd-1122/code/tests/container.sh
```

容器验证需要隔离的 Docker BuildKit 和 curl，成功时看到 SMOKE PASSED。切换服务要用干净副本。按模板校验 Dockerfile 及忽略文件，只打包 image/，使用非 root 账号和运行时配置。禁止写入密钥。

在 Settings → CI/CD → Runners 中创建受限 Runner。lab-build 临时隔离运行供应商代码，使用非特权 BuildKit，不挂载宿主机 Docker 接口。lab-analysis 独立访问 SonarQube，只给分析任务项目级短期凭据，质量门必须返回通过。两者不得访问生产网络和凭据。

控制项目只使用自己的受保护专用 Runner。启用每次干净检出，关闭无标签任务。所有主机使用相同、只读的 /etc/delivery/service.json。标签只用于调度，权限由独立身份、执行器和网络限制。以下工具安装到可信 PATH。

| Runner 标签 | 工作 | 依赖及授权 |
|---|---|---|
| pilot-quarantine | 读取 GitLab 已登记的真实作业，逐文件取回并比对，查询 SonarQube，独立复扫 bundle.tar，产生单独交接记录 | Python 3.12、Trivy、crane。仅 SOURCE_READ 和 SONAR_READ，无注册表写权和签名私钥 |
| pilot-upload | 按交接哈希校验、上传候选并回读摘要 | Python、crane，仅测试候选区写权限，不持有签名密钥 |
| pilot-sign | 比较扫描与上传两份记录，按摘要签名并验签，不接收镜像包 | Python、crane、Notation、签名服务及指定仓库签名写权限。优先内部密钥服务 |
| pilot-controller | 写入受控 GitOps、开审和合并申请、检查目标、显式同步第二个模拟集群、发送状态 | 固定 Linux 单主机，Python、PyYAML、Git、crane、Notation 只读验签、kubectl、argocd、Kustomize。使用 SOURCE_READ、SONAR_READ、REQUESTS_BOT 及受限 Git、集群、Argo 身份。这里不存签名私钥 |
| lab-regression | requests 中只检查数据结构 | 独立无部署权限的 Python 执行器 |

SOURCE_READ 为业务项目只读 API 凭据，需要被允许读取受限制的制品。SONAR_READ 仅能查询对应项目。REQUESTS_BOT 对 requests 使用项目范围 API 凭据，bot_id 填实际机器人数字用户 ID。单独为 Git 配置受限凭据助手。禁止把密钥填在配置示例、Git URL 或流水线输入。使用受控主机的作业级密钥注入，切勿在供应商项目设置这些变量。

确保 GitLab 通过受信站点直接提供制品。客户端拒绝重定向，使用外部对象存储时先配置受信代理。SonarQube 需能提供任务、分析版本和质量门结果，找不到匹配记录即停止。Trivy 漏洞库需保持更新。配置候选标签不可变、单平台 linux/amd64。Notation 使用 strict 验签，仅信任内部指定身份和对应命名空间，先实测仓库可读写签名并阻止错误签名。CCR 未实测，不能关闭验签绕过不兼容。

</details>

<details>
<summary><strong>5　配置签名和准入服务，再启用调度</strong></summary>

先与[集群侧操作](https://github.com/1056604657/gitops/blob/main/COPY.md)配套准备地址和身份。控制主机创建 /var/lib/delivery，属主为 Runner 执行用户，权限 0700。部署仓库 code/tools 只读放到 /opt/delivery/tools。控制端配置路径 /etc/delivery/service.json。先关闭所有调度。

### 1. 签名与验证

从内网副本取完整 release-management 模块。签名端、控制端和准入服务分别使用独立的 Notation 配置目录。验证端只需受信 CA 和仓库只读权，只有签名端有私钥使用权。内网准备 Notation 1.3.2、crane、Python 3.12、PyYAML 6.0.3 和系统受信 CA。注册表、证书检查服务和 GitLab 走内网。

1. 按[样例](code/release-management/bridge/trustpolicy.example.json)手动准备 trustpolicy.json。registryScopes 精确到一个应用仓库，禁止通配。填写实际签发机构、签名证书主题和证书库名。签名证书主题以内部 PKI 核验结果为准。
2. 在各自专用的空白配置目录按官方方式导入受信 CA 和策略。以下命令只作用于本地试点账号。使用前检查 HOME、XDG_CONFIG_HOME 和当前身份，不得覆盖共享配置。
3. 在[配置样例](code/release-management/bridge/config.example.json)中同步填写 notation_store、notation_identity、registry、service 和 signing_key。配置只保存密钥别名。禁止使用跳过策略、通配身份、覆盖项或多个匹配规则。验证端将策略和信任根只读挂载。

```bash
notation cert add --type ca --store project-a-lab /etc/delivery/signing-ca.crt
notation policy import /etc/delivery/trustpolicy.json
notation policy show
notation verify "$IMAGE_BY_DIGEST"
```

最后一步使用已知签名的内网演练制品。再用未签名、错误身份和撤销证书样本验证拒绝行为，确认内网吊销检查和失联处理。CCR 若不能保存或取回签名，保持停发。

### 2. 准入服务

从部署侧操作页准备服务地址、TLS 证书、独立验证 CA 和 Argo 身份。先停止控制项目调度，确认没有在途单。仅在隔离环境生成本次运行配置并设 enabled 为 true，更新 policy_revision。控制端和准入端用同一份受管配置。策略升级后重做 STG 验证并重新申请，禁止直接修改旧单。

| 配置 | 取值 |
|---|---|
| admission_url | 内部 HTTPS 服务地址，路径固定 /validate |
| admission_ca_sha256 | 对注册时使用的完整 CA PEM 文件执行 sha256sum，填入 64 位小写摘要 |
| argo_prd_user | 由集群审计确认的同步 ServiceAccount 用户名。示例见配套 RBAC |
| SOURCE_READ、REQUESTS_READ | 分别为业务项目和申请项目提供只读 API 凭据。验证能查成员、Issue、MR、审批、版本和文件。由进程环境注入 |
| 运行环境 | 只读 CCR 凭据、专用 Notation 验证配置、TLS 私钥。禁止放入 REQUESTS_BOT、Git 写入凭据、签名私钥或集群管理凭据 |

在同一台隔离 Linux 控制主机运行**独立的准入进程**。为它使用单独的服务容器或进程隔离环境，只读挂载受保护状态目录、审核过的代码和配置。保持控制端目录 0700 和文件 0600，可用映射后的相同文件属主 UID 读取，禁用特权和额外挂载权限，隔离进程空间和其他凭据。必须共享同一台主机的同一文件系统和锁，禁止复制数据库、NFS 或双写。使用独立服务管理器监控，切勿作为业务 CI 作业启动。

```bash
cd /opt/delivery/release-management
python3 bridge/admission.py --config /etc/delivery/service.json \
  --state /var/lib/delivery --cert /etc/delivery/tls.crt \
  --key /etc/delivery/tls.key --listen 127.0.0.1 --port 8443
```

示例仅监听回环地址。在同一网络空间的受管内网网关转发到此 TLS 端口并验证后端证书。API Server 到网关使用独立证书和访问控制，限制来源、并发、请求大小及超时，条件允许时启用双向认证。禁止公网入口、明文转发、缓存批准结果或将错误改为允许。标准库服务器仅供隔离试点，尚无多机容灾。服务端最多同时处理 8 个请求，超过 18 秒不给出允许，集群侧超时 20 秒。制品和 API 查询慢时应先处理延迟。

在模拟 PRD 完成未授权拒绝测试后，按下一项手动运行一次。首单通过再安排调度。

</details>

<details>
<summary><strong>6　供应商提单、项目经理审批、运维执行</strong></summary>

| 人员 | 需要做的事 |
|---|---|
| 供应商 | 合并 STG，等检查和部署完成。验收后在本服务 GitLab 建一张带 release 标签的 Issue，把[示例 JSON](code/release-management/bridge/request.example.json)直接粘贴到描述，修改本次信息 |
| 本项目 PM 或替补 | 在内部 requests 查看发布 MR 的 Changes。核对制单人、验收、影响、时段、版本、旧基线和完整目标。点一次 Approve 就授权在该时段执行，无需再点 Merge 或登录 Argo CD |
| 部门管理员 | 接入项目，设定名单、模板、检查和停发条件。日常无需逐单批准。未通过检查或状态未知时处理异常 |

pipeline 填业务项目默认分支的数字流水线 ID。start、last_start 填 UTC 时间，末尾带 Z。北京时间需减 8 小时。示例时段须替换。Normal Release 是计划发布，Special Release 还需填写 urgency。申请一经提交，请勿编辑。要撤回先关闭原 Issue 并核对控制任务是否已停止。若要重提，新开 Issue。关闭 MR 不能替代撤回原 Issue。合并完成后不得假定撤回能取消在途操作。

仅支持 application-only 的同摘要滚动发布。纯 SQL、混合数据库变更、配置专单、跨服务、按环境重新打包或编译均未接入此执行器。遇到这些变更应停用此路径。结构校验不能从业务代码判断是否暗含数据库迁移，演练账号不得拥有数据库写权。验收字段由申请人提交，PM 需要核对原始结果。

**运维操作**

先用部门账号在控制项目 Run pipeline，选择受保护 main 与 action 输入。stage 检查最新成功的 main 候选并发 STG。tick 读取业务 Issue、生成 MR 和复核已批准申请，每次运行推进一个阶段。notify 处理待发通知。只有这三个 inputs，不接受任意分支、镜像或命令。

完成首单演练后由部门设置调度。tick 可每分钟一次，按实例最小间隔调整。stage 可定时轮询，先评估重复扫描及签名开销。只处理 main 最新一条流水线，最新失败或尚未完成时不会倒发旧版。已验证的流水线不会再部署 STG。当前未做自动去重下载、重复签名抑制或全量历史队列。

Teams 默认关闭。如有已批准的内网消息转发服务，将 TEAMS_WORKFLOW 指向该内部 HTTPS 入口后启用 notifications，单设 notify 调度。只发送服务、单号与阶段。失败保留队列，不重跑发布。通知可能重复，另为失败的 GitLab 作业设告警。未向任何真实频道发送信息。

控制器发起同步后，准入授权最长 120 秒，并受发布时段和证据有效期限制。GitLab、签名或校验异常时停止。实际运行版本和业务探测都要验收。

</details>

<details>
<summary><strong>7　停发和故障核对</strong></summary>

在控制主机使用部门授权账号操作。以下文件只影响新步骤，无法撤回已被目标端接受的动作。

```bash
touch /var/lib/delivery/STOP
sqlite3 -readonly /var/lib/delivery/delivery.db 'SELECT seq,stamp,id,phase,sent FROM events ORDER BY seq DESC LIMIT 20;'
```

可使用 STOP-go-api 只停一个服务。查看制单、写入、同步或观察阶段时要同时检查 GitLab、GitOps、Argo、实际 Pod 和业务指标。断联时禁止把超时视为未执行。核对后由原责任人移除自己创建的标记。不要用删除状态库、手工改成功或重复执行来解除阻断。

仅在 syncing 或 observing 中断、确认目标已达到预期时，在受控主机从 release-management 的内部副本执行下面的核对命令。把 7 换为原业务 Issue 的 IID。它只重新读取目标和观察结果，通过后更新本地记录，不触发合并、推送或同步。

```bash
python3 bridge/controller.py reconcile --issue 7 --config /etc/delivery/service.json --tools /opt/delivery/tools --state /var/lib/delivery
```

其他阶段不确定、实际部分失败或基线不符时继续停发。仅可按预案人工核实与恢复。本版没有通用解锁、自动回退或数据库执行器。单机日志无法替代独立防篡改审计。本版增加了集群侧授权复查和短时拒绝机制。已通过准入的请求仍可能继续，尚未完成真实控制面、撤回竞态及恢复验证，不能开放生产。

</details>

旧版完整设计和操作记录保留在[整理前的固定版本](https://github.com/1056604657/cicd-1122/tree/dd37d3018947659d17f9b6e6aa6a44783e68b888)。日常只维护首页和本页。
