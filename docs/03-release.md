# 03　生产发布操作规范

[文档首页](../README.md) · [流水线与部署架构](02-pipeline.md) · [异常处置](04-exceptions.md)

适用于单服务应用滚动发布。申请由供应商提交，审批由项目 PM 或授权替补执行。以下编号及时间为格式示例，不代表已完成的实际发布。

## 发布记录与责任人

| 记录 | GitLab 位置 | 用途 |
|---|---|---|
| 流水线 `912` | 业务项目 `applications/project-a/go-api` → Build → Pipelines | 供应商提供主干流水线链接、提交号和测试范围 |
| Issue `#7` | 同一业务项目 → Issues | 供应商提交正式申请。使用项目内编号关联本次变更 |
| MR `!88` | 审批项目 `releases/project-a/requests` → Merge requests | 机器人生成发布计划，PM 复核并审批 |
| `go-api-issue-7` | 控制项目 → Pipelines → `release` 作业 | 运维查询执行阶段和结果，向 PM 提供证据 |

跨项目引用须附项目路径和链接。业务 MR 只用于合并代码，不能替代生产审批 MR。

## STG 验收与申请条件

1. 供应商确认 `main` 流水线成功。运维提供 `go-api-ci-912` 的 `tested` 记录、受测提交号、完整镜像摘要及快照。模式 B 另附生产摘要、配置差异和生产包隔离测试记录。
2. 供应商按本次实际变更执行功能与回归测试，保存测试时间、执行人、结果、遗留问题和脱敏证据。测试期间若 STG 再次部署，须确认每项证据所属版本。
3. PM 确认验收记录与申请版本一致。控制器关联已保存的 STG 记录，不验证业务用例是否执行，也不要求申请时 STG 仍在运行该版本。

### 示例服务的验收范围

[go-api 路由](../code/demo-projects/go-api/main.go)及[环境配置](https://github.com/1056604657/gitops/tree/2df6f0fd9b25c00dcacacff360d0ce1576af9fbf/code/projects/project-a/go-api)定义以下接口。实际项目应另列受影响的业务路径和验收标准。

| 接口 | 预期结果 | 检查方 |
|---|---|---|
| `GET /healthz` | HTTP 200，内容 `ok` | 发布控制器、Kubernetes 探针 |
| `GET /version` | HTTP 200，内容为完整业务提交号 | 发布控制器 |
| `GET /readyz` | HTTP 200，内容 `ok` | Kubernetes 就绪探针 |
| `GET /` | JSON 中 `service=go-api`，`environment` 与目标环境一致 | 供应商人工复测。控制器未自动检查该接口 |

## 供应商提交生产申请

业务项目进入 **Issues → New issue**，添加 `release` 标签。Description 仅填写完整 JSON。示例中的 QA-42 为验收记录，CHG-27 为影响评估和恢复方案，实际使用时替换记录编号、流水线 ID 和时间。

```json
{
  "scope": "application-only",
  "pipeline": 912,
  "kind": "Normal Release",
  "purpose": "发布 go-api 服务信息接口版本",
  "impact": "仅更新 go-api，无数据库或中间件操作。影响评估、恢复步骤及值守安排见 CHG-27。",
  "start": "2030-07-18T12:00:00Z",
  "last_start": "2030-07-18T12:30:00Z",
  "acceptance": "STG 验收记录 QA-42，服务名、环境标识和版本核对通过。",
  "urgency": ""
}
```

### 字段规则

| 字段 | 要求 |
|---|---|
| `scope` | 固定为 `application-only`。其他变更按[专项流程](04-exceptions.md#需要专项评审的变更)处理 |
| `pipeline` | 主干流水线数字 ID，正整数 |
| `kind` | `Normal Release` 或 `Special Release` |
| `purpose` | 发布目的和变更范围 |
| `impact` | 影响、依赖、风险及恢复预案引用 |
| `start`、`last_start` | UTC 时间，格式见示例。开始时间须早于最晚启动时间。示例对应北京时间 2030 年 7 月 18 日 20 点至 20 点 30 分 |
| `acceptance` | 实际验收范围、结论和内部证据引用 |
| `urgency` | 临时发布必填。计划发布规范要求留空，程序允许非空 |

[form_for 与 intent](../code/release-management/bridge/approval.py)要求九个字段完整、无重复或额外字段。描述少于 4096 个字符，四个说明字段各不超过 512 个可打印字符。系统检查申请人、成员资格、标签及申请内容。证据链接是否可访问、影响评估是否完整由 PM 核实。

受保护写入也必须处于申请时段内。最晚启动时间需预留同步时间。创建后保留原申请，讨论放在关联记录。控制器会复核 Issue 更新时间，正式内容变化按[撤回与重提](04-exceptions.md#撤回与重提)处理。

## 审批单定位

在审批项目的 **Merge requests** 中搜索 `go-api-issue-7`。核对发布机器人身份、来源分支 `release/go-api-issue-7`、目标 `main`。在 **Changes** 中应仅新增 `requests/go-api-issue-7.json`。未生成审批单时由运维[核查控制任务](07-operations.md#常见故障)，禁止人工创建替代 MR。

## PM 审批清单

在[审批项目 MR](#审批单定位)的 **Changes** 查看发布计划。以下点号表示 JSON 层级。任一项未确认时暂缓审批。

- [ ] **申请主体**　`request.iid` 和 `request.author` 对应业务原单及授权申请人。服务和发布类型正确。
- [ ] **测试证据**　`request.pipeline` 与 `evidence.pipeline` 一致。QA-42 的提交号、测试范围和结果符合本次变更。
- [ ] **安全与质量**　运维提供必检结果和有效期。`evidence.analysis` 为质量分析标识，`evidence.evidence` 记录报告摘要。`evidence.security` 与顶层 `security` 分别对应候选、发布阶段的附加任务。仅启用内置检查时两者可为空。
- [ ] **交付方式**　按下表核对 `mode`、两套环境的完整镜像地址和证据。仅提交号或标签相同不能放行。
- [ ] **目标及差异**　核对 `target.service`、`target.path` 和 `rendered` 中的命名空间、镜像、副本及配置。审批 MR 新增完整计划，运维另行提供与现网的差异。
- [ ] **恢复条件**　对照 `baseline` 和 CHG-27 核实当前版本、恢复目标、触发条件、执行人及数据兼容性。首次部署基线可能为 `null`，须明确撤场方案。
- [ ] **时段和值守**　核对 UTC 与当地时间、值守人、复测人、停发条件及通知范围。

| `mode` | PM 核对内容 |
|---|---|
| `A` | `tested.image` 与 `target.image` 完整地址相同，摘要均为 `evidence.digest` |
| `B` | 确认服务已登记。`tested.image` 摘要、`evidence.digest` 和 `evidence.production.stg_digest` 一致。`target.image` 使用同一仓库及 `evidence.production.digest`。核对两份证据的提交号和流水线编号一致，`evidence.production.comparison.files` 只包含批准的配置路径和两端校验值。核实两包扫描、签名、`security.stg` 与 `security.prd` 中的必检任务，特别是 `security.prd.isolated-production-test` 对应的生产包测试报告 |

[审批项目流水线](../code/release-management/bridge/requests.yml)检查申请文件、JSON、文件名与 ID，以及 `application-only` 或 `application-rollback` 范围。回滚单还检查事故编号、前序计划、复扫对象和快照差异，审批步骤见[第 04 章](04-exceptions.md#生产回滚审批)。完整授权和版本校验由[审批模块](../code/release-management/bridge/approval.py)与[控制器](../code/release-management/bridge/controller.py)执行。

## 审批决定

| 决定 | 操作 |
|---|---|
| 批准 | 在审批 MR 的 **Overview** 点击 **Approve**。由机器人执行合并。到达授权时段后，后续 `tick` 通过复核即可部署，无二次确认 |
| 暂缓 | 记录缺失证据。仅缺访问权限时恢复访问后复核。版本、测试结论、时段或正式单据变化时撤回重提 |
| 拒绝 | 不批准 MR，通知供应商关闭业务 Issue，保留拒绝理由，由运维核实未继续执行 |
| 已批准后撤回 | 立即联系运维停发并关闭业务 Issue，按[异常处置](04-exceptions.md)核实在途操作 |

## 核对上线结果

审批 MR 已合并不代表部署完成。由运维提供 [控制器状态](07-operations.md#状态与下一步) 和实际运行证据。`completed` 后供应商按授权范围复测并确认关键指标。业务异常时进入[故障处置](04-exceptions.md#上线异常)。

控制器不自动回写原 Issue。PM 确认技术与业务结果后，由有权限的经办人在原 Issue 补充以下记录并关闭。

```text
项目及服务　project-a / go-api
业务申请　#7　审批 MR　!88　主干流水线　912（附链接）
批准人及批准时间　____　执行起止时间、时区　____
技术结论及证据链接　____
业务提交号　____　实际镜像摘要　____　生产快照提交号　____
业务复测人、时间、关键用例、结果及记录链接　____
异常及恢复情况　____　最终运行版本　____
结单结论及确认人　____
```
