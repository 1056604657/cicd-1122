# 取用 CI 模板、Demo 和工具

[首页](README.md) · [手动配置](manuals/gitlab.md) · [取 GitOps 部署文件](https://github.com/1056604657/gitops/blob/main/COPY.md)

**v0.11-lab**　[生产准入试点](manuals/admission.md) · [百度云内网构建与 Dockerfile 标准](manuals/intranet.md) · [手动操作与验证边界](manuals/lab.md) · [固定版本目录](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code) · [下载完整版本 ZIP](https://github.com/1056604657/cicd-1122/archive/c91caf425ab5ccf4edf6588f35de43c7fd605039.zip)

[v0.11 手动联调与权限](manuals/bridge.md)

**新增准入依赖**　请同时更新两库的控制端、集群工具及配置，不能混用 v0.10。先读[准入手册](manuals/admission.md)，不得将 bootstrap 下的权限资源批量导入。

先按内网手册替换地址、复核摘要和模板。只取 ZIP 的 `code/` 下所需内容。文档请读 main，代码请按下表配套下载。演练不接生产。

| 仓库 | 配套代码提交 |
|---|---|
| CI/CD | [c91caf425a](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code) |
| GitOps | [957919639b](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code) |

## 按需要选择

| 要复制的内容 | 本版目录 |
|---|---|
| 内网配置与镜像清单 | [code/intranet/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/intranet) |
| 公共 CI 模板 | [code/ci-templates/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/ci-templates) |
| Java 服务 | [code/demo-projects/java-api/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/demo-projects/java-api) |
| Python 服务 | [code/demo-projects/python-api/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/demo-projects/python-api) |
| Go 服务 | [code/demo-projects/go-api/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/demo-projects/go-api) |
| Node.js 服务 | [code/demo-projects/node-api/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/demo-projects/node-api) |
| Vue 前端 | [code/demo-projects/frontend-web/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/demo-projects/frontend-web) |
| 发布控制与准入策略 | [code/release-management/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/release-management)、[code/policies/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/policies) |
| GitLab 交接、签名、审批和执行配置 | [bridge/](code/release-management/bridge/) |
| 联合回归入口 | [code/tools/](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code/tools) |

## 如何取用

**单文件**　从本页的版本链接进入文件，网页上选择复制原始内容或 **Raw**。不要从方案里的片段拼接完整配置。

**完整模块**　打开指定版本，选择 **Code → Download ZIP**。解压后只复制选定模块内的文件到对应 GitLab 项目根目录。保留子目录、隐藏文件和依赖锁。不要把外层仓库目录、其他服务、手册或归档一并导入。

**跨仓库配套**　按照模块标注的兼容版本获取 GitOps 部署文件。记录两个仓库各自的标签或提交 SHA。不要把两个仓库不同时期的默认分支直接拼在一起。

## 复制后先检查

- [ ] 核对模块版本、必需依赖和文件清单，确认包含所需的隐藏文件。
- [ ] 在内部替换示例项目标识、模板引用、镜像地址等参数。密钥只通过受控系统注入。
- [ ] 在隔离环境验证后再按手册接入。未标注通过的步骤按待验证处理。
