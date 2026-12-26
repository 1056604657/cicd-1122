# GitLab CI/CD 与发布管理

**v0.11-lab 隔离试点**　[生产准入试点](manuals/admission.md) · [百度云内网构建与 Dockerfile 标准](manuals/intranet.md) · [联调接入](manuals/bridge.md) · [本地演练](manuals/lab.md) · [浏览本版代码](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code) · [下载与复制](COPY.md)

[控制程序与配置](code/release-management/bridge/) · [申请单示例](code/release-management/bridge/request.example.json) · [验证记录与待测项](manuals/results.md)

五个服务已用缓存镜像和已有制品完成本地容器验证。示例地址不可直接部署，先按内网手册准备 CCR 和依赖仓库。可在临时 Git 仓库演练计划发布、临时发布和失败恢复。 设计基线为 v0.7。[试点适配器](manuals/bridge.md)默认关闭，真实 GitLab 和集群尚未联调。请勿接入生产。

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
