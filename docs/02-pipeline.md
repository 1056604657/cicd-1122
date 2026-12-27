# 02　流水线与部署架构

[文档首页](../README.md) · [管理范围与职责](01-overview.md) · [生产发布操作规范](03-release.md)

## 业务流水线

供应商在公司 GitLab 开发或从外部仓库提交代码，均须运行公司管理的 CI 模板。业务项目通过 **Build → Pipelines** 查询执行结果。外部流水线记录不能替代内部验证。

[公共模板](../code/ci-templates/common.yml)允许 MR 事件及受保护默认分支的 `push`、`web` 事件。MR 执行前四个阶段，主干增加 `candidate`。控制器要求默认分支为 `main`。首阶段两个作业可并行运行。

| 阶段 | 作业 | 执行内容及证据 |
|---|---|---|
| `verify` | `verify` | 校验 `verify.sh` 摘要，执行语言对应的编译、测试及覆盖率检查，生成构建输出 |
| `verify` | `source-security` | Trivy 扫描文件系统中的漏洞及敏感信息，输出 `source.json` |
| `quality` | `quality` | SonarScanner 绑定提交号，最多等待质量门禁 600 秒，保留 `.scannerwork/report-task.txt` |
| `package` | `package` | 校验 Dockerfile 及相关受管文件，使用 BuildKit 生成 `bundle.tar` 和 `bundle.sha256` |
| `inspect` | `image-security` | Trivy 检查镜像和镜像配置，输出 `scan.json` 和 CycloneDX 成分清单 `sbom.cdx.json` |
| `candidate` | `candidate` | 复核包校验值与报告文件，汇总制品，输出 `evidence.sha256` 和 `source.ref` |

两项 Trivy 扫描均设置 `CRITICAL,HIGH` 和 `--exit-code 1`。SonarQube 质量规则由服务端配置。候选制品配置保留 7 天，发布证据时效另按服务策略计算。业务流水线不执行生产部署。

### 语言模板与示例门槛

| 模板 | 构建与测试 | 覆盖率依据 |
|---|---|---|
| [Java](../code/ci-templates/java-api.yml) | JDK 21、Maven、JaCoCo | [行覆盖率 75%](../code/demo-projects/java-api/pom.xml) |
| [Go](../code/ci-templates/go-api.yml) | gofmt、模块校验、go vet、单元测试、编译 | [语句覆盖率 75%](../code/demo-projects/go-api/verify.sh) |
| [Python](../code/ci-templates/python-api.yml) | Ruff、pytest、wheel | [demoapi 模块 85%](../code/demo-projects/python-api/verify.sh) |
| [Node.js](../code/ci-templates/node-api.yml) | ESLint、Jest、TypeScript | [controller.ts 行覆盖率 80%](../code/demo-projects/node-api/package.json) |
| [Vue](../code/ci-templates/frontend-web.yml) | Vitest、Vite | [config.js 行覆盖率 90%](../code/demo-projects/frontend-web/vite.config.js) |

以上为示例项目阈值。统计范围不同，接入时须复核测试对象和门槛。平台固定部分脚本及打包文件的摘要，应用内测试代码和构建配置仍需代码评审。

## 制品与部署链路

```mermaid
flowchart TD
    A["GitLab 业务项目"] --> B["候选制品及报告"]
    B --> C["发布控制器"]
    P["审批项目 MR"] -->|生产授权| C
    C -->|复核、上传、签名| D["项目 PLF 的 CCR"]
    C -->|快照及目标| G["共享 GitOps 仓库"]
    G --> S["STG Argo CD 自动同步"]
    G --> R["PRD Argo CD"]
    C -->|显式同步| R
    S --> T["STG 集群"]
    R --> U["PRD 集群"]
    D -.->|镜像拉取| T
    D -.->|获批生产摘要| U
```

### STG 部署

受保护控制项目通过[控制流水线](../code/release-management/bridge/control.yml)执行 `action=stage`。触发方式为 GitLab 手动运行或计划任务。未配置调度时，业务主干成功后仍需运行控制任务。

| 阶段 | 作业 | 处理逻辑 |
|---|---|---|
| `collect` | `collect` | 读取最新主干流水线，核对分支提交、六个成功且不可忽略失败的作业及 Runner 名单。比对原作业制品，复核 SonarQube 结果并独立复扫镜像。最新流水线未成功时不选择旧版本 |
| `upload` | `receipt`、`publish` | 分别传递复核记录、上传镜像并回读摘要 |
| `sign` | `sign` | 比对复核和上传记录，使用 Notation 签名并验签 |
| `deploy` | `staging` | 生成 STG 快照，切换目标，完成运行验证后记录 `tested` |

[制品处理](../code/release-management/bridge/supply.py)保留内置检查。[额外安全检查](../code/release-management/bridge/security.py)按任务配置向部门 HTTPS 网关查询结果。`candidate` 在上传前查询，`release` 在生成生产计划时绑定 STG 快照并在执行时复核。网关、报告来源认证和扫描工具运行由内部安全平台或受托方实施。供应商申请不包含跳过检查的字段。

### PRD 审批与同步

1. `action=tick` 运行 `release` 作业。[Controller.propose](../code/release-management/bridge/controller.py) 获取已验证的 STG 记录，复核证据时效、生产基线及镜像交付规则，写入候选快照并创建审批 MR。此时不切换生产目标。
2. 后续 `tick` 在审批和时间条件满足后重新核对申请、审批记录、制品和基线，合并审批 MR，更新生产目标并发起同步。审批前后的核对要求见[生产发布操作规范](03-release.md)。
3. [准入服务](../code/release-management/bridge/admission.py)校验受保护写入的执行身份、授权时间、申请、签名和资源内容。实际保护范围由[注册规则](https://github.com/1056604657/gitops/blob/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/tools/registration.py)决定。
4. 控制器完成运行观察并记录 `completed`。业务复测与关闭 Issue 由项目人员执行。`action=notify` 仅处理通知。

## 镜像交付模式

交付方式由运维在服务登记中确定。供应商提交同一份九字段申请，不能选择模式、上传生产包或填写生产摘要。

| 模式 | STG 实际部署 | PRD 可部署的制品 |
|---|---|---|
| A　同一镜像，默认 | 通过复核的候选镜像 | 同一仓库、同一摘要。环境参数在部署时注入 |
| B　受控双镜像，限历史项目 | 含已登记测试配置的候选镜像 | 平台从该镜像追加一层已登记的非敏感生产配置，须取得针对生产摘要的隔离测试结果 |

1. 模式 B 在 `collect` 中执行[配置层生成与校验](../code/release-management/bridge/pair.py)。核对原始层和配置文件，保留原镜像各层及运行配置，追加配置层。记录文件路径、两份内容摘要、原始文件系统、运行配置及新增层的校验值。业务代码只构建一次。
2. [制品复核](../code/release-management/bridge/supply.py)对生产包另做 Trivy 扫描并生成 SBOM。两包分别上传、回读摘要、签名和验签。STG 只部署测试包。两包中任一份校验失败均停止。
3. 模式 B 的额外 `candidate` 任务检查原始候选。STG 技术验证完成后，普通 `release` 任务分别核验两个摘要，`isolated-production-test` 只核验生产摘要。该测试由获准的安全平台在隔离条件下执行，控制器读取与本次 STG 记录绑定的报告。接口和登记方法见[第 06 章](06-setup.md#历史项目双镜像接入)。
4. 控制器将获准的生产摘要写入快照，PM 按[审批清单](03-release.md#pm-审批清单)确认差异。回滚使用上一生产快照中已批准的生产摘要，不重新生成配置层。见[回滚操作](07-operations.md#生产回滚操作)。

## GitOps 目标与运行验证

[Kustomize 输入](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/projects/project-a/go-api)包含公共组件、服务基础配置与环境差异。控制器将渲染结果固定在 `snapshots/`，`target.yaml` 指定快照及提交。[ApplicationSet](https://github.com/1056604657/gitops/blob/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/tools/bootstrap.py)只跟踪登记路径。单独修改公共组件不切换已部署目标。

[公共工作负载](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/components/workload)配置滚动更新，`maxSurge=1`、`maxUnavailable=0`。示例 STG 为一个副本，PRD 为两个副本。上线前须评估额外容量及新旧应用同时运行时的兼容性。

| 核对对象 | 证据 |
|---|---|
| 业务提交 | `evidence.sha` 与 `/version` 返回值 |
| 镜像内容 | STG 对照 `evidence.digest`，PRD 在模式 A 对照同一值、模式 B 对照 `evidence.production.digest`。分别核对计划中的镜像与实际 Pod |
| 部署目标 | `target.revision` 对应 GitOps 提交，`target.snapshot` 标识清单内容。环境间副本和命名空间不同，快照可不同 |

[Delivery.confirm 与 observe](https://github.com/1056604657/gitops/blob/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/tools/delivery.py)核对 Argo CD、Deployment、Pod 及 HTTPS 接口。部署验证要求 `/healthz` 和 `/version` 返回 HTTP 200，内容分别为 `ok` 和业务提交号。此项检查不覆盖业务功能。
