# 手动配置 GitLab 第一个项目

[首页](../README.md) · [发布规范](../docs/release.md) · [平台架构与验收](../docs/platform.md) · [取代码](../COPY.md)

本手册从已安装、可以登录的 GitLab Self-Managed 开始。用一个虚构的订单服务演练建组、建仓、分权、分支保护和单人审批。全程可手动操作，不需要初始化工具。除 Runner 主机注册外，本章均在网页操作。

**完成标志**　供应商能提交本项目的合并请求（MR），不能直接写集成分支或访问生产 GitOps。主责 PM 或替补一人可以批准本项目的发布申请。没有接入流水线之前，合并应保持阻断。完成本章不代表已部署应用。

本文按 GitLab Premium 的英文菜单编写。不同版本可能显示不同名称。尚未在实机演练。首次操作请使用隔离的测试实例和虚构账号，勿填入生产凭据。

## 0. 先记录环境

- [ ] 从帮助菜单的 Help 页面记录 GitLab 版本，由管理员核对订阅层级。没有付费许可时，先阅读第 5 节的免费版说明。
- [ ] 准备可创建顶层组的管理账号，以及互不共用的测试身份。建议分别使用供应商、部门制单员、项目 PM、替补 PM 和其他项目 PM。
- [ ] 先关闭真实发布通道。本次不导入历史快照，不配置真实密钥，不接入生产集群。若使用现有实例，先核对继承的成员、Runner、变量和组策略，记录原值。
- [ ] 每一步保存后刷新页面。检查权限时用对应测试账号重新登录，避免用管理员视角判断普通用户能否操作。

## 1. 手动建组和仓库

1. 在 GitLab 顶栏选择 **Create new → New group → Create group**。名称和路径均填 `delivery-lab`，可见性选 **Private**，选择 **Create group**。该组只用于演练。
2. 打开根组，选择 **New subgroup**。部分版本在 **New project/subgroup** 下。按下表从左至右逐层创建子组，沿用 Private。表中路径均相对根组。
3. 在最后一级父组内选择 **New project → Create blank project**。项目名填最后一段路径，核对命名空间，选择 **Private**，勾选 **Initialize repository with a README** 后创建。第一次只使用空白项目。
4. 打开 **Code → Branches**，确认默认分支。以下示例使用 `main`。实际名称不同时，全章使用实际名称，不要保护一个不存在的分支。

| 父组路径 | 项目名 | 用途 |
|---|---|---|
| platform | ci-templates | 平台公共 CI 模板 |
| applications / project-a | order-api | 供应商提交测试代码 |
| releases / project-a | requests | 部门审核申请清单，不能直接部署 |
| platform | release-control | 仅平台维护的发布执行逻辑 |
| platform | gitops | 所有项目共用的私有部署仓库。STG、PRD 在目录中分别登记 |
| database / project-a | changes | 数据库变更材料与执行记录 |

**核对**　例如订单项目地址应以 `delivery-lab/applications/project-a/order-api` 结尾。GitLab 中的 Project 对应一个仓库。这些是未来私有 GitLab 中的项目，现有两个公开示例仓库不需要增加。

## 2. 先授权部门，再授权项目

### 部门只配置一次

1. 由平台负责人保留演练根组的 Owner 权限，负责成员、保护规则和紧急停发。另建私有组 `pipeline-admins`，只加入本人和指定同事，使用实名账号。核对父组继承，避免其他人获得管理权。
2. 用有权共享的 Owner 账号，分别在 `applications` 和 `releases` 父组打开 **Manage → Members → Invite a group**，邀请 `pipeline-admins`，上限选 **Maintainer**。在管理员组内给需要管理的直接成员至少 Maintainer。再把同一组分别邀请到 `platform/ci-templates`、`platform/release-control` 两个项目，上限同样选 Maintainer。
3. 不向管理员组开放整个 platform 父组。在 `platform/gitops` 单独给该组 Reporter 供查阅。平台负责人保留管理设置的权限，日常修改统一走受控任务。供应商不得读写控制项目和 GitOps 仓库。私有模板只对确需读取的身份单独授权。
4. 用指定同事的账号检查现有项目，再在父组下建一个空白子项目检查继承。共享权限受成员本身角色和共享上限限制，另有直接或继承授权时还须查最高有效角色。若实例禁止组共享或权限未下传，改在相应子组或项目逐项绑定、验证，再接入发布。

### 每个项目单独配置

进入目标项目的 **Manage → Members → Invite members**，选择测试账号与角色。外部人员填写到期时间，点击 **Invite**。需要对子组下全部项目统一授权时才在子组操作。不要在根组邀请供应商。

| 项目 | 测试身份 | 角色与范围 |
|---|---|---|
| order-api | 本项目供应商 | Developer，可创建分支、提交 MR |
| ci-templates | 需要解析私有模板的运行身份 | 按最小读权限授权，初次可用 Reporter 验证。模板中不能包含密钥 |
| requests | 部门制单员、项目 PM、替补 PM | 本项目 Developer，审批人名单在第 5 节单独指定 |
| changes | 负责本项目的 DBA | 按职责分配审阅或维护权限，数据库执行账号不进入代码仓库 |

在本轮手动演练中由制单员模拟录入申请。未来交付方从业务项目提交候选编号，由平台代建申请。交付方无需获得发布项目的 Developer 权限。不得在允许制单员或 PM 提交分支的 requests 项目放置生产凭据或生产执行器。

**权限边界**　Maintainer 是高权限角色，可调整多项项目设置。只有能受托维护规则的同事才加入该组。部门负责人掌握组成员和授权回收，定期检查保护规则与审计记录。仅负责审批的 PM 无需加入。

**核对**　查看成员列表中的来源和最高有效角色。子项目低权限不能抵消从父组继承的高权限。供应商用浏览器打开 platform/gitops 的地址，应无法读取内容。若可见，先查父组成员、共享组和项目可见性。

## 3. 配置分支保护

逐个打开项目的 **Settings → Repository → Branch rules**。已有默认分支规则时选择 **View details** 编辑。否则选 **Add branch rule → Branch name or pattern**，选中目标分支并创建。旧版本可以在 **Protected branches** 查找对应设置。

在 **Protect branch** 下分别编辑并保存以下字段。每一行都关闭 **Allowed to force push**。

| 项目默认分支 | Allowed to merge | Allowed to push and merge |
|---|---|---|
| order-api | Developers + Maintainers | No one |
| requests（本轮演练） | No one | No one |
| ci-templates、release-control、changes | Maintainers | No one |
| platform/gitops 初始状态 | No one | No one |

**注意**　禁止直推要显式选 **No one**，不能留空。检查默认规则和通配符规则是否同时命中，避免更宽松的规则放开写入。后续仅向指定身份授予必要的分支权限，允许改哪些目录由控制任务另行校验。不要为了测试把生产写权限给所有 Maintainer。

业务项目用默认分支作为 STG 集成分支。供应商可以合并通过检查的 MR。生产使用已通过验收的候选编号，不能直接跟随业务分支的新提交。

**共享 GitOps 仓库**　只需创建一次。按[目标目录示例](https://github.com/1056604657/gitops/blob/main/docs/targets.md)为每个服务登记 STG、PRD 记录。接入受控写入任务前先禁止写入。接入时只开放给指定写入身份，保留强推禁令。没有原生目录级写令牌，逐个测试跨项目和跨环境变更被拒绝。控制器仅只读拉取。检查供应商成员及组继承，不能直接打开共享仓库。不要把密钥放在任何目录或历史提交中。

## 4. 强制流水线通过

在 order-api、requests 和其他需要合并的项目分别进入 **Settings → Merge requests → Merge checks**。

1. 勾选 **Pipelines must succeed**。
2. 不勾选 **Skipped pipelines are considered successful**。
3. 保存后，创建一条只修改 README 的测试 MR。没有流水线时应无法合并。等正式模板就绪后，用一次失败和一次成功的流水线分别验证。

此设置只能检查 GitLab 运行的流水线结果。生产执行项目还需独立验证所有必检任务和制品来源。不能仅凭业务仓库的绿色状态允许生产发布。

## 5. 给一个项目配置一人审批

**Premium**　只在本项目的 requests 仓库操作。以下步骤不会给 STG 添加人工审批。

1. 进入 **Settings → Merge requests → Merge request approvals → Approval rules → Add approval rule**。
2. 名称填 `project-a-production`，目标选默认分支，**Approvals required** 填 **1**。在同一条规则的 **Add approvers** 中选主责 PM 和替补 PM，保存。分成两条各需一人的规则可能导致两人都要批准。
3. 在同页 **Approvals** 或 **Approval settings** 中，开启禁止创建人批准、禁止提交人批准、禁止在 MR 内修改审批规则。新提交时选择 **Remove all approvals**。这项设置无法单独证明获批修订一致，须按[清单与审批事件](../docs/control.md)独立核验。保存并确认没有继承的额外规则改变审批人数。
4. 由制单员在新分支修改 README，创建目标为默认分支的 MR。检查审批栏明确列出本项目的审批组，要求一人批准。申请人、提交人与批准人分开。名单失效或没有合格人选时禁止启用正式通道，不能依赖系统自动处理无效规则。
5. 确认只有本项目合格人员能满足该规则。演练中保持 requests 禁止合并。正式试点接入控制任务并验证后，仅将 **Allowed to merge** 指定给受控合并账号，保留禁止直推。它按获批修订合并，PM 无需另点 Merge。仅有合并事件不能部署。若当前许可无法限制合并身份，先保持关闭。

**增加一次名单失效测试**　在隔离的演练项目记录原审批规则。将可选人员缩减到不足以满足规则的状态，检查非授权人员的批准是否被 GitLab 计入。根据[审批规则说明](https://docs.gitlab.com/user/project/merge_requests/approvals/rules/)，人数不足时其他成员的批准也可能计数。付费版也要按[执行前复核](../docs/control.md)独立拒绝名单外的实际批准人。测试后恢复名单，重新创建申请验证。执行控制尚未接入时，只记录页面行为，不能宣称已阻断部署。

**Free / CE**　普通 MR 的赞同无法强制阻止合并。保留 requests 与生产目标的禁止写入设置。可以手动演练建组、分支和测试流程。独立审批校验服务尚未实现前，不能用手工评论、标签或普通按钮模拟已强制执行的生产审批。

**管理员入口**　按第 2 节配置管理组。成员可以兼任项目 PM，两个名单独立授权。业务项目的 Maintainer 不因此获得控制项目的操作权。手动入口接入后按[管理员操作和验收](change-review.md)测试。

## 6. 有 Runner 主机后再做

首次演练没有 Runner 主机时，将此项记为待办，继续做权限测试。不要为通过测试而取消第 4 节的检查。

1. 准备已安装 GitLab Runner 的隔离测试主机。在 order-api 打开 **Settings → CI/CD → Runners → Create project runner**。选择主机系统，标签填 `lab-build`，关闭 **Run untagged jobs**，保留允许普通功能分支执行的能力。
2. 点击 **Create runner**。按当前实例页面生成的注册命令在对应主机执行，填写实例根地址，选择主机已准备好的执行器。注册令牌只用于该主机，禁止保存到仓库、截图或工单。
3. 回到 Runners 列表，确认在线且仅分配给预期项目。检查当前项目可用的组级和实例级 Runner，排除不合适的执行器。
4. 在 release-control 使用另一台隔离主机创建项目 Runner，标签填 `lab-release`，勾选 **Protected**，关闭无标签任务，限制为本项目使用。不要把它分配给业务仓库或 requests。
5. 检查作业详情中的实际 Runner ID。仅用标签不能隔离权限。业务任务即使声明发布标签，也不能由发布主机执行。

## 7. 手动验收与纠错

| 用谁测试 | 做什么 | 应看到什么 |
|---|---|---|
| 供应商 | 新建业务分支并提 MR，尝试在默认分支直接提交 | 可提 MR，不能直接提交 |
| 供应商 | 打开 platform/gitops、platform/release-control | 无法读取或操作 |
| 制单员 | 新建申请并尝试批准自己提交的内容 | 无法满足审批条件 |
| 其他项目 PM | 尝试访问或批准本项目申请 | 无访问权或不能满足指定规则 |
| 主责 PM、替补 PM | 用两条不同的 MR 各自单独批准一条 | 每条只需一人满足审批规则，剩余流水线检查继续生效 |
| 制单员 | 获批后再提交实质内容变化，另测相同差异的 rebase | 即使 GitLab 仍显示已批准，执行端也按修订变化拒绝旧批准 |
| 供应商与部门流水线管理员分别测试 | 处理指定检查异常 | 供应商无权操作，管理员可以仅对本次候选跳过允许项，下一次恢复默认检查 |
| 部门管理员 | 查看两个项目及新项目，尝试管理任务和直推 GitOps | 能按保护规则管理项目流水线，不能直接改部署记录 |
| 已撤权的同事 | 退出管理组后重新登录并重试管理作业 | 受控操作被拒绝。若还有管理权限，排查直接、继承和共享授权 |
| 平台维护者 | 查看申请获批但尚未执行时的生产目标记录 | 目标未变更 |
| 供应商，待正式 CI 接入 | 分别运行失败、跳过和成功的必检流水线 | 前两种不能合并，合规成功后可自行合并 |

**异常恢复**　如果错误开放了权限，先冻结发布、暂停相关 Runner 并收紧分支规则。移除错误授权的实际来源，检查受影响时段的提交、MR 和任务。若令牌可能泄露，撤销并轮换。按记录恢复原设置，重新执行越权测试。不要删除仓库或清空历史来纠正权限问题。

**记录格式**　每次保留步骤编号、实例版本、测试身份、实际值、预期结果、实测结果、内部凭证链接和复测日期。编号 1–5 先验证 GitLab 设置。第 6 节和依赖真实流水线的测试独立标记为待验证。没有实测的条目不得勾选通过。

## 8. 手工配置与可选工具的关系

手工填写的参数和第 7 节的预期结果是后续初始化工具的核对依据。计划支持只读检查、差异预览及选择性应用。已手工配置的项目可只检查，不强制托管。后续新增自动化操作时，应同步记录人工操作路径、所需权限、验证方式及恢复办法。没有对应网页入口的项目写明官方 CLI 或 API 的手工操作。

## GitLab 官方参考

- [共享组与项目](https://docs.gitlab.com/user/project/members/sharing_projects_groups/) 与 [角色权限](https://docs.gitlab.com/user/permissions/)
- [创建组](https://docs.gitlab.com/user/group/) 与 [项目成员](https://docs.gitlab.com/user/project/members/)
- [保护分支](https://docs.gitlab.com/user/project/repository/branches/protected/) 与 [流水线合并条件](https://docs.gitlab.com/user/project/merge_requests/auto_merge/)
- [审批规则](https://docs.gitlab.com/user/project/merge_requests/approvals/rules/) 与 [审批设置](https://docs.gitlab.com/user/project/merge_requests/approvals/settings/)
- [Runner 作用范围与注册](https://docs.gitlab.com/ci/runners/runners_scope/)
