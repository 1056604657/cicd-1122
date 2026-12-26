# v0.11 隔离试点 · 从 GitLab 候选到单人审批

**启用前先看[准入安装与拒绝测试](admission.md)。** 只使用隔离的模拟目标。服务尚未就绪时保持生产调度关闭。

先按[百度云内网构建与 Dockerfile 标准](intranet.md)准备镜像和服务。下文用于部署的 code/ 路径对应已审核的内网副本，使用生成工具时从 deploy/ 取对应文件。本地回归仍用原始版本。

[首页](../README.md) · [取文件](../COPY.md) · [准备 GitLab](gitlab.md) · [集群侧配置](https://github.com/1056604657/gitops/blob/main/manuals/bridge.md) · [代码](../code/release-management/bridge/)

**状态**　首批联调代码，默认关闭。启用后会产生真实写入。只对虚构 project-a 的一个 Demo 和两套隔离测试集群使用，文中 PRD 指模拟目标。不要连接公司生产。上次的离线演练脚本不参与本次授权。

## 先看日常操作

| 人员 | 需要做的事 |
|---|---|
| 供应商 | 合并 STG，等检查和部署完成。验收后在本服务 GitLab 建一张带 release 标签的 Issue，把[示例 JSON](../code/release-management/bridge/request.example.json)直接粘贴到描述，修改本次信息 |
| 本项目 PM 或替补 | 在内部 requests 查看发布 MR 的 Changes。核对制单人、验收、影响、时段、版本、旧基线和完整目标。点一次 Approve 就授权在该时段执行，无需再点 Merge 或登录 Argo CD |
| 部门管理员 | 接入项目，设定名单、模板、检查和停发条件。日常无需逐单批准。未通过检查或状态未知时处理异常 |

pipeline 填业务项目默认分支的数字流水线 ID。start、last_start 填 UTC 时间，末尾带 Z。北京时间需减 8 小时。示例时段须替换。Normal Release 是计划发布，Special Release 还需填写 urgency。申请一经提交，请勿编辑。要撤回先关闭原 Issue 并核对控制任务是否已停止。若要重提，新开 Issue。关闭 MR 不能替代撤回原 Issue。合并完成后不得假定撤回能取消在途操作。

仅支持 application-only 的同摘要滚动发布。纯 SQL、混合数据库变更、配置专单、跨服务、B/C 类重建均未接入此执行器。遇到这些变更应停用此路径。结构校验不能从业务代码判断是否暗含数据库迁移，演练账号不得拥有数据库写权。验收字段由申请人提交，PM 需要核对原始结果。

## 1. 无基础设施时先跑本地测试

按[本地手册第 1 节](lab.md)取两库配套代码并准备 Python 3.12、PyYAML、Git、Kustomize 5.7.1，使用 Linux。以下命令在两个仓库的共同父目录执行。

```bash
sh cicd-1122/code/tools/check.sh gitops/code
python3 cicd-1122/code/tests/bridge_flow.py gitops/code -v
```

第二行只重复最后 15 项。测试会创建临时裸仓库，克隆、渲染、提交、并发推送和读回均为真实本地操作。GitLab、SonarQube、签名状态和集群响应使用测试替身。测试不会写入 GitHub 或真实集群。

## 2. 管理员手动建项目

以一个 go-api 为例。先按[GitLab 配置](gitlab.md)与[业务流水线](lab.md)建组，保持生产通道关闭。试点选择自建 Premium，优先使用支持流水线 inputs 与 maintainer 制品访问级别的 GitLab 18.4 以上版本。Free 版不要启用本执行器。

| 内部位置 | 复制内容和设置 |
|---|---|
| applications/project-a/go-api | 复制 code/demo-projects/go-api 内全部文件。在设置里强制外部 CI 入口，供应商 Developer，禁直推和强推 main。创建 release 标签，确认供应商可为本项目 Issue 添加该标签 |
| platform/ci-templates | 复制 code/ci-templates 内容，保护 lab-v0.11。令实际 ci_config_path 与配置完全一致，禁止业务用户覆盖项目设置 |
| releases/project-a/requests | 将 [requests.yml](../code/release-management/bridge/requests.yml) 作为根 .gitlab-ci.yml。禁止业务人员写入，保护 main 和 release/*，仅指定机器人能创建申请分支和合并 main，禁强推。关闭 squash 和自动删除源分支，使用普通合并提交 |
| platform/release-control | 复制 code/release-management 的内容，保留 bridge 目录及同级 gate.py 和 handoff.py。另将 [control.yml](../code/release-management/bridge/control.yml) 复制为根 .gitlab-ci.yml。只有部门授权管理员能维护，保护 main，禁止流水线变量覆盖。不要向供应商共享 |
| platform/gitops | 按[集群侧手册](https://github.com/1056604657/gitops/blob/main/manuals/bridge.md)复制部署输入。共享一个内部私有仓库。控制任务用单独写入身份 |

在 requests 的审批设置中创建 project-a-production 规则，批准数 1，名单仅本项目内部 PM 和替补。要求有效流水线、重置新提交的批准，禁止自批、提交人批准及编辑单个 MR 的规则。审批规则只覆盖 main。取消机器人其他合并途径。使用受限测试账号验证权限。控制器还会检查真实申请人、审批人、成员状态、MR 唯一修订、差异和合并后的文件。仅一个项目同时有一张活动申请，旧申请未处理时后续单等待。

## 3. 分开配置执行身份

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

## 4. 配置和运行

1. 按[配置样例](../code/release-management/bridge/config.example.json)逐个填写数字 ID、Runner 允许名单、GitLab、SonarQube、registry、服务和集群映射。registry 填仓库主机加项目路径，不带协议或服务名。试点工具只接受一层项目路径。policy_revision 改为内部审核后的策略版本，代码或授权变更时更新。先保持 enabled 为 false。
2. 在控制主机创建专用持久目录 /var/lib/delivery，属主为 Runner 执行用户，权限 0700。把已核验 GitOps 版本的 code/tools 目录复制到 /opt/delivery/tools，设为 Runner 只读。不要从供应商仓库加载 Python。必须是一个持久控制主机和一个本地文件系统，不能多副本或 NFS。
3. 在 GitLab CI Lint 展开并检查三个项目配置。按[部署端步骤](https://github.com/1056604657/gitops/blob/main/manuals/bridge.md)确认只连隔离目标后，再在演练主机将 enabled 改为 true。启用后有真实的写入动作。
4. 先用部门账号在控制项目 Run pipeline，选择受保护 main 与 action 输入。stage 检查最新成功的 main 候选并发 STG。tick 读取业务 Issue、生成 MR 和复核已批准申请，每次运行推进一个阶段。notify 处理待发通知。只有这三个 inputs，不接受任意分支、镜像或命令。
5. 完成首单演练后由部门设置调度。tick 可每分钟一次，按实例最小间隔调整。stage 可定时轮询，先评估重复扫描及签名开销。只处理 main 最新一条流水线，最新失败或尚未完成时不会倒发旧版。已验证的流水线不会再部署 STG。当前未做自动去重下载、重复签名抑制或全量历史队列。
6. Teams 默认关闭。如有已批准的内网消息转发服务，将 TEAMS_WORKFLOW 指向该内部 HTTPS 入口后启用 notifications，单设 notify 调度。只发送服务、单号与阶段。失败保留队列，不重跑发布。通知可能重复，另为失败的 GitLab 作业设告警。未向任何真实频道发送信息。

## 5. 停发与断点核对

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
