# GitLab CI/CD 与发布管理

**v0.8-lab 首批可运行示例**　[手动操作](manuals/lab.md) · [浏览本版代码](https://github.com/1056604657/cicd-1122/tree/e042dfcd263241bdd5834102c9f9a97fac45f74f/code) · [下载与复制](COPY.md)

五个服务已通过本地构建和容器冒烟验证。可在临时 Git 仓库演练计划发布、临时发布和失败恢复。 设计基线为 v0.7。真实 GitLab、扫描服务和集群接入待测，生产通道保持关闭。

[实测结果与未接入项](manuals/results.md) · [一页看懂发版](docs/release.md) · [设计总览](docs/design.md) · [本轮复核](docs/review.md) · [取代码](COPY.md)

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

设计放在 `docs/`，手册放在 `manuals/`。实现放在 `code/`，取用页记录版本、依赖与验证状态。

<details>
<summary>历史资料</summary>

[旧版离线快照](archive/legacy/README.md) 仅供追溯。旧模板、旧 Demo 和旧 GitOps 配置均未纳入新版验收。

</details>
