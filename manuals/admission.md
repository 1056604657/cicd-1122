# v0.11-lab · 生产准入隔离试点

[固定版本](../COPY.md) · [控制器联调](bridge.md) · [集群手工配置](https://github.com/1056604657/gitops/blob/main/manuals/admission.md) · [验证记录](results.md)

**范围**　只在空白、独立的演练集群试用。PRD 是模拟目标。适用于 project-a 的一个服务、同一镜像摘要和滚动部署。默认关闭。STG 保持供应商自助，Normal 和 Special 都只需项目 PM 或其内部替补批准一次。供应商、PM 都无需登录 Argo CD。

## 一次批准如何对应一次交付

1. 供应商完成 STG 验收，在业务 GitLab 提 Issue。平台生成完整生产快照与申请 MR。PM 核对来源、范围、验收、基线和执行时段。涉及 SQL、环境重新构建或多服务时停止本路径。
2. 合并前、写入生产指针前、实际同步前和观察后，控制器读取模拟 PRD 的准入注册，检查 CA 哈希、地址、命名空间、匹配规则和失败策略。任何不符都会停止后续步骤。已写入的 Git 提交不会自动撤销。
3. 选中正确的应用修订后，控制器复核授权，持有 Linux 文件锁，在发出同步命令前记录开始时间。授权最迟在 120 秒、申请的 last_start 或证据到期三者中最早的时点结束。请为申请预留足够时间。控制任务退出会释放锁。窗口内允许同一批内容的干跑、重试与多个资源写入，不保证单次消费或整批原子性。
4. Kubernetes API Server 每次匹配到写入时调用 HTTPS 准入服务。服务检查实际调用身份、锁、停止标记、STG 记录、已批准快照和实际对象。按摘要重验签名，使用只读账户重新读取 GitLab 已合并内容、审批及原 Issue，最后再检查授权状态和时间。失败、异常或不可达时拒绝。各资源均通过并经观察后才记为完成。
5. 任一时刻可由管理员停发。停止标记只拦截尚未通过检查的写入。已接收的操作、已创建的工作负载及其副本仍可能继续。发现部分成功，按文末核对，严禁清空数据库后重试。

## 管理员手工准备

### 1. 签名与验证

从[内网副本](intranet.md)取完整 release-management 模块。签名端、控制端和准入服务分别使用独立的 Notation 配置目录。验证端只需受信 CA 和仓库只读权，只有签名端有私钥使用权。内网准备 Notation 1.3.2、crane、Python 3.12、PyYAML 6.0.3 和系统受信 CA。注册表、证书检查服务和 GitLab 走内网。

1. 按[样例](../code/release-management/bridge/trustpolicy.example.json)手动准备 trustpolicy.json。registryScopes 精确到一个应用仓库，禁止通配。填写实际签发机构、签名证书主题和证书库名。签名证书主题以内部 PKI 核验结果为准。
2. 在各自专用的空白配置目录按官方方式导入受信 CA 和策略。以下命令只作用于本地试点账号。使用前检查 HOME、XDG_CONFIG_HOME 和当前身份，不得覆盖共享配置。
3. 在[配置样例](../code/release-management/bridge/config.example.json)中同步填写 notation_store、notation_identity、registry、service 和 signing_key。配置只保存密钥别名。禁止使用跳过策略、通配身份、覆盖项或多个匹配规则。验证端将策略和信任根只读挂载。

```bash
notation cert add --type ca --store project-a-lab /etc/delivery/signing-ca.crt
notation policy import /etc/delivery/trustpolicy.json
notation policy show
notation verify "$IMAGE_BY_DIGEST"
```

最后一步使用已知签名的内网演练制品。再用未签名、错误身份和撤销证书样本验证拒绝行为，确认内网吊销检查和失联处理。CCR 若不能保存或取回签名，保持停发。

### 2. 准入服务

从[集群侧手册](https://github.com/1056604657/gitops/blob/main/manuals/admission.md)准备服务地址、TLS 证书、独立验证 CA 和 Argo 身份。先停止控制项目调度，确认没有在途单。仅在隔离环境生成本次运行配置并设 enabled 为 true，更新 policy_revision。控制端和准入端用同一份受管配置。策略升级后重做 STG 验证并重新申请，禁止直接修改旧单。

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

### 3. 启用顺序和异常处置

- 按集群手册先做拒绝测试。确认准入服务使用独立只读凭据，控制器只读注册对象。再启动控制项目调度，重跑 STG、申请和 PM 审批。先验证一个服务。
- 审计关联 API Server 的请求 UID、准入服务标准错误输出、控制器事件、GitLab MR、快照与 Argo 同步记录。当前仅记录 UID、决策、成功单号或失败类型，仍需公司集中只读留存和告警。
- 若有超时、证书故障或控制器退出，保留 STOP。对照[断点核对](bridge.md)查看每个资源和现网副本。只读 reconcile 不签发授权。确认未完成或混合版本时先走人工恢复评审。本版没有自动回滚或通用解锁。
- 只读检查仍依赖控制主机、内部 GitLab、PKI 和集群管理员可信。不能防止有权替换准入配置、控制主机或控制平面的人绕开本策略。生产前还须独立保护这些权限，验证撤回竞态、网络故障、恢复及审计留存。
