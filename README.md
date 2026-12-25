# GitLab CI/CD 与发布管理

**预研设计 v0.7**　目前只做方案复核，尚未接入真实环境。新版流水线、Demo 和部署文件待实现。

[一页看懂发版](docs/release.md) · [设计总览](docs/design.md) · [本轮复核](docs/review.md) · [取代码](COPY.md)

## 日常发版

供应商自助发 STG。上生产时，供应商提一张单，本项目 PM 或授权替补一人决定是否放行。建议由控制任务在获批时段自动执行并验证。部门管理员统一管规则和异常，日常无需逐单到场。

- [计划发布和临时发布怎么选](docs/changes.md)　含紧急修复、纯配置、SQL 和回退。
- [PM 看什么，部门管理员能做什么](manuals/change-review.md)　含异常操作与拒绝测试。
- [如何防止换包、重复发版和过期执行](docs/control.md)　含批准失效和暂停条件。

## 自己手动配置

1. [从空白 GitLab 建立第一个项目](manuals/gitlab.md)　建组、授权、保护分支、单人审批、Runner。
2. [核对 GitOps 接入条件](https://github.com/1056604657/gitops/blob/main/manuals/preflight.md)　检查集群、镜像仓库和环境隔离。
3. [试点与验收](docs/platform.md)　先用一个服务验证正常发布、拒绝和恢复。

## 技术设计

- [CI 流水线](docs/pipeline.md) · [安全检查与跨环境镜像差异](docs/security.md)
- [共享 GitOps 仓库目录](https://github.com/1056604657/gitops/blob/main/docs/targets.md) · [Kustomize 与 Argo CD](https://github.com/1056604657/gitops/blob/main/docs/deployment.md)
- [方案对比与灾备验证](docs/evaluation.md)

## 取用文件

[CI 模板、示例与工具](COPY.md) · [Kubernetes 部署文件](https://github.com/1056604657/gitops/blob/main/COPY.md)

设计放在 `docs/`，手册放在 `manuals/`。首批实现交付时再创建 `code/`，取用页记录版本、依赖与验证状态。

<details>
<summary>历史资料</summary>

[旧版离线快照](archive/legacy/README.md) 仅供追溯。旧模板、旧 Demo 和旧 GitOps 配置均未纳入新版验收。

</details>
