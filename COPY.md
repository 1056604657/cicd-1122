# 取用 CI 模板、Demo 和工具

[首页](README.md) · [手动配置](manuals/gitlab.md) · [取 GitOps 部署文件](https://github.com/1056604657/gitops/blob/main/COPY.md)

**当前没有新版代码可取。** 下表中的路径为规划。新版完成验收后，每个模块在此列出固定版本链接、目标 GitLab 项目、必需依赖和验证记录。旧快照不属于新版交付。

## 按需要选择

| 要复制的内容 | 计划目录 |
|---|---|
| 公共 CI 模板 | `code/ci-templates/` |
| Java 服务 | `code/demo-projects/java-api/` |
| Python 服务 | `code/demo-projects/python-api/` |
| Go 服务 | `code/demo-projects/go-api/` |
| Node.js 服务 | `code/demo-projects/node-api/` |
| Vue 前端 | `code/demo-projects/frontend-web/` |
| 发布控制与准入策略 | `code/release-management/`、`code/policies/` |
| 可选初始化与核查工具 | `code/tools/` |

## 文件发布后如何取用

**单文件**　从本页的版本链接进入文件，网页上选择复制原始内容或 **Raw**。不要从方案里的片段拼接完整配置。

**完整模块**　打开指定版本，选择 **Code → Download ZIP**。解压后只复制选定模块内的文件到对应 GitLab 项目根目录。保留子目录、隐藏文件和依赖锁。不要把外层仓库目录、其他服务、手册或归档一并导入。

**跨仓库配套**　按照模块标注的兼容版本获取 GitOps 部署文件。记录两个仓库各自的标签或提交 SHA。不要把两个仓库不同时期的默认分支直接拼在一起。

## 复制后先检查

- [ ] 核对模块版本、必需依赖和文件清单，确认包含所需的隐藏文件。
- [ ] 在内部替换示例项目标识、模板引用、镜像地址等参数。密钥只通过受控系统注入。
- [ ] 在隔离环境验证后再按手册接入。未标注通过的步骤按待验证处理。
