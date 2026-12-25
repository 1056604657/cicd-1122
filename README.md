# GitLab CI/CD 与发布管理

[设计总览](docs/design.md) · [手动配置 GitLab](manuals/gitlab.md) · [看发布方案](docs/release.md) · [取代码](COPY.md) · [去 GitOps](https://github.com/1056604657/gitops)

**预研设计 v0.6**　当前用于方案比选，部署拓扑、许可与策略参数待测。新版 CI 模板和 Demo 尚未发布。

## 发版时从这里开始

- [两种生产发布分类 · Normal Release 与 Special Release](docs/changes.md)
- [部门管理员怎样控制流水线](manuals/change-review.md)
- [所有项目共用一个 GitOps 仓库](https://github.com/1056604657/gitops/blob/main/docs/targets.md)
- [PM 核对单与拒绝场景](manuals/change-review.md)
- [本轮复核发现、标准依据和未验证项](docs/review.md)

## 先用手机看这三页

1. [哪些已明确，哪些可调整](docs/design.md)　十项选型与切换条件。
2. [一次生产发版如何控制](docs/control.md)　授权、批准失效、重试与并发。
3. [怎样验证更安全](docs/evaluation.md)　对照试验、灾备和决策记录。

## 我想自己配

1. [从空白 GitLab 建立第一个项目](manuals/gitlab.md)　建组、授权、分支保护、单人审批和 Runner 注册。
2. [核对 GitOps 接入条件](https://github.com/1056604657/gitops/blob/main/manuals/preflight.md)　检查集群、镜像仓库和环境隔离。
3. [查看验收计划](docs/platform.md)　从一个服务开始，验证成功、拒绝和恢复流程。

## 我想看方案

- [CI 流水线](docs/pipeline.md)　五类服务、两种源码入口、统一检查和制品留档。
- [发布流程](docs/release.md)　供应商自助发 STG，项目授权人一人批准 PRD，含 SQL 和回退。
- [安全与制品](docs/security.md)　外部安全服务接入、报告有效期、不同环境镜像差异。
- [平台架构](docs/platform.md)　Runner、项目隔离、多云规划和试点验收。
- [GitOps 部署](https://github.com/1056604657/gitops/blob/main/docs/deployment.md)　Argo CD 管理范围与生效条件。

## 我想拿文件

[取 CI 模板、示例与工具](COPY.md) · [取 Kubernetes 部署文件](https://github.com/1056604657/gitops/blob/main/COPY.md)

日常查阅使用 `main`。设计放在 `docs/`，手册放在 `manuals/`，可复制的实现统一放在 `code/`，首批代码交付时再创建。取用页记录各模块的版本、依赖与验证状态。

<details>
<summary>历史资料</summary>

[旧版离线快照](archive/legacy/README.md) 仅供追溯。旧模板、旧 Demo 和旧 GitOps 配置均未纳入新版验收。

</details>
