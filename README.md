# Kubernetes 应用 CI/CD 与发布管理规范

**适用范围**　外包开发、公司自建 GitLab、Kubernetes 应用滚动发布。本文档对应 v0.13-lab 隔离试点，尚未通过生产环境验收。

**发布授权**　供应商通过公司流水线交付 STG。PRD 由本项目一名授权 PM 或替补审批。平台复核版本、审批和执行时段后发起部署。技术验证完成后，供应商复测，PM 确认业务结果并结单。

## 文档目录

| 章节 | 适用场景 |
|---|---|
| [01　管理范围与职责](docs/01-overview.md) | 方案评审、责任分工、试点验收 |
| [02　流水线与部署架构](docs/02-pipeline.md) | 作业顺序、质量门禁、制品及部署链路 |
| [03　生产发布操作规范](docs/03-release.md) | 申请、审批、验证与结单 |
| [04　临时发布与异常处置](docs/04-exceptions.md) | 撤回、故障、回滚审批与专项变更 |
| [05　版本基线与离线验证](docs/05-lab.md) | 代码获取、版本核对、回归测试 |
| [06　内网部署与服务接入](docs/06-setup.md) | 内网依赖、GitLab 权限、双镜像接入、集群准入 |
| [07　运行维护与试点验收](docs/07-operations.md) | 调度、状态查询、停发、回滚及恢复核对 |

**常用操作**　[PM 审批清单](docs/03-release.md#pm-审批清单) · [上线异常](docs/04-exceptions.md#上线异常) · [停发与恢复](docs/07-operations.md#停发与恢复)

**历史项目与故障恢复**　[镜像交付模式](docs/02-pipeline.md#镜像交付模式) · [双镜像接入](docs/06-setup.md#历史项目双镜像接入) · [PM 审批回滚](docs/04-exceptions.md#生产回滚审批) · [运维执行回滚](docs/07-operations.md#生产回滚操作)

## 实现与版本管理

[应用示例](code/demo-projects/) · [CI 模板](code/ci-templates/) · [发布控制器](code/release-management/bridge/) · [GitOps 部署仓库](https://github.com/1056604657/gitops)

详细规范统一维护在 [docs/](docs/)。发布至 Confluence 时记录文档提交号和[两仓代码基线](docs/05-lab.md#代码基线校验)。涉及流程、权限、字段或状态的变更应同步复核对应章节。公司配置、制品和审批记录仅保存在授权内网系统。
