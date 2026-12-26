# v0.11-lab · 从本地演练到首个 GitLab 候选

[首页](../README.md) · [取固定版本](../COPY.md) · [手动配置 GitLab](gitlab.md) · [部署端手册](https://github.com/1056604657/gitops/blob/main/manuals/lab.md)

**先跑第 1 节。** 只需要两个仓库的文件、Python、Git、OpenSSL 和 Kustomize。不会创建云资源、发送消息、执行 SQL 或推送外部 Git 仓库。以下均使用虚构项目，在有权使用的隔离环境操作。

## 1. 不装 GitLab 也能演练

使用 Linux、Git 2.30+、Python 3.12、PyYAML 6.0.3、Kustomize 5.7.1、OpenSSL 3。回归会在 127.0.0.1 临时监听随机端口以测试 HTTPS，不连接外部服务。安装源使用内部核准的镜像或离线包。检查工具来源和校验值。请从获准的中转端带入配套的两个固定版本 ZIP。解压后分别命名为 cicd-1122 和 gitops，在它们的父目录执行下列命令。提前将校验过的 PyYAML wheel 放在 /opt/wheels。

```bash
python3 -m venv .lab
. .lab/bin/activate
python -m pip --disable-pip-version-check install --no-index --find-links=/opt/wheels PyYAML==6.0.3
kustomize version
sh cicd-1122/code/tools/check.sh gitops/code
```

预期看到 29 项 CI 及发布规则测试、10 组渲染摘要、STG 写入范围和重复执行检查、1 项运行摘要、2 项准入注册与授权测试和 15 项跨仓库测试。两段 Git 历史分别展示计划发布成功和临时发布恢复。任何报错先停止，检查命令返回码。

| 想单独演练 | 从上面的工作目录执行 |
|---|---|
| 正常发 Java | `python3 cicd-1122/code/release-management/rehearse.py gitops/code` |
| 临时发 Go，含 DBA 回执和失败恢复 | `python3 cicd-1122/code/release-management/rehearse.py gitops/code --service go-api --special --sql --failure` |
| 换成其他服务 | 将服务名换成 python-api、node-api、frontend-web |
| 模拟审批失效、换包和跳过扫描 | `python3 -m unittest discover -s cicd-1122/code/tests -v` |

演练会在临时目录建 Git 仓库，真实生成快照和目标提交。退出后临时仓库清理。传入的 GitOps 目录含 Python 工具，只能使用已审核版本。服务身份、审批、时钟、扫描结论、锁、制品摘要、数据库回执、业务结果均为模拟数据。示例里的 `pass` 不能作为真实准入证据。

需要在 GitLab 跑联合回归时，在独立私有演练项目放两个文件夹。把 CI 仓库 code 的内容放进 `ci/`，把 GitOps 仓库 code 的内容放进 `gitops/`。把 `ci/release-management/lab.yml` 复制为根目录 `.gitlab-ci.yml`。使用带上述依赖的隔离 Runner，标签 `lab-regression`。只运行受保护默认分支，禁止接入真实环境变量、集群和写入令牌。

## 2. 自己构建一个 Demo

另开干净的 Linux amd64 环境。每个服务均从空白构建目录开始，切换服务时重新取干净副本。先按[百度云内网构建与 Dockerfile 标准](intranet.md)生成 private-lab/deploy，并配置好只读拉取权限。下例从上述父目录开始。Docker 测试只在隔离主机运行，业务 Runner 不挂载 Docker socket。

| 目录 | 准备工具 | 验证内容 |
|---|---|---|
| java-api | JDK 21、Maven 3.9 | Spring Boot、MockMvc、JUnit、JaCoCo、可执行 JAR |
| python-api | Python 3.12、pip，激活单独的虚拟环境 | FastAPI、Ruff、pytest、coverage、wheel 与带哈希的离线依赖 |
| go-api | Go 1.27.5、C 工具链、awk | Gin、gofmt、vet、单测、覆盖率、静态二进制 |
| node-api | Node.js 22.12+、npm | NestJS、ESLint、Jest、TypeScript、生产依赖 |
| frontend-web | Node.js 22.12+、npm | Vue 3、Vitest、Vite、Nginx、外部运行配置 |

```bash
cd private-lab/deploy/demo-projects/java-api
export CI_COMMIT_SHA=c91caf425ab5ccf4edf6588f35de43c7fd605039
sh verify.sh
sh ../../../../cicd-1122/code/tests/container.sh
```

这里的版本号仅供本地演练。实际 GitLab 构建使用业务仓的真实提交值。Python 服务要在运行 verify.sh 之前执行 `python3 -m venv .venv && . .venv/bin/activate`。容器测试还需要 Docker BuildKit 和 curl。Docker 的构建上下文是构建生成的 `image/`，Dockerfile 位于服务根目录。脚本映射随机本地端口，校验健康、就绪、版本和首页，最后删除测试容器，保留镜像。看到 `SMOKE PASSED` 代表本次验证通过。

负向验证可在独立副本中把版本断言改为错误预期，再运行 verify.sh。失败后不得继续打包。前端覆盖率统计只包括运行配置解析，未做浏览器端回归。Java 的依赖由父 POM 管理，未产出全量 Maven 锁。工具版本仅供复现，接入前须根据维护周期、来源和漏洞结果重新核准。

## 3. 手动接入 GitLab

1. 按[建组和授权](gitlab.md)先创建私有演练项目。把审核过的 `private-lab/deploy/ci-templates/` 的**内容**复制到 `delivery-lab/platform/ci-templates` 根目录。创建并保护标签 `lab-v0.11`，限制创建、删除和重绑。稳定后建议在内部使用审核过的完整提交 SHA。
2. 将 private-lab/deploy/demo-projects/ 下一个 Demo 目录的内容连同隐藏文件导入一个业务项目。默认分支设为受保护的 STG 集成分支。示例 include 方便本地试跑。正式试点需在 **Settings → CI/CD → General pipelines → CI/CD configuration file** 由管理员设置外部入口，例如 `java-api.yml@delivery-lab/platform/ci-templates:lab-v0.11`，其余语言替换文件名。验证实际版本支持此语法、引用版本和同项目 local include。核对触发身份对模板的读取权限。供应商只能修改业务仓库。
3. 配置 `lab-build` 隔离临时 Runner，支持 Linux amd64、非特权 rootless BuildKit、较大的作业制品及离线依赖代理。构建脚本会执行供应商代码。禁止挂载宿主接口、使用生产凭据或接入管理网。镜像按摘要锁定，切换到内部镜像源后先核对同步摘要。配置 Trivy 数据库和 Java 索引来源，确保版本和更新时效可验证。
4. 单设 `lab-analysis` 隔离分析 Runner。仅给该作业提供允许访问的内部 SONAR_HOST_URL 和单项目分析权限的短期 SONAR_TOKEN。不得把令牌作为所有作业可见的普通变量。使用管理员强制的任务配置或受控凭据服务，限制网络、禁用任意流水线变量覆盖。若还无法限制令牌使用，保持该作业关闭凭据并阻断晋级。项目键为 `lab-<GitLab数字项目ID>`，预先绑定质量门，核对 SonarQube 对 MR 分析的许可与配置。
5. 在 **Build → Pipeline editor → Validate** 查看合并后的 YAML 和 MR、默认分支两种流水线。模板使用 `artifacts:access: maintainer`，建议 GitLab 18.4 及以上，较早版本需另做受限留存。设置制品容量覆盖镜像归档。缩小作业令牌授权范围，制品下载角色本身不能限制所有作业令牌。
6. 新建测试 MR。检查语言验证、源码扫描、SonarQube 等待质量门、BuildKit 打包、Trivy 镜像检查及 CycloneDX 清单。验证失败时供应商不能合并。默认分支成功后才有 candidate。缺少扫描服务或报告应失败，不能手工将其标绿。

本版按每服务一个项目演练。仓库可改的 verify.sh、Dockerfile、扫描配置和测试无法单独证明合规。对照业务仓库外的受控验证器、复核真实作业和服务端报告、来源签名、隔离测试、审计留存等完成前，禁止授予发布资格。

## 4. 核对候选包并转入隔离 STG

本节仅解释旧版手工交接。v0.11 控制器使用独立取证与签名流程，按[联调手册](bridge.md)运行，不要把手工结果提交给执行器。

由部门从 GitLab 作业下载 candidate 到独立隔离目录。先核对可信 GitLab 项目、流水线、最终合入提交、Runner、作业状态、模板版本与制品来源。限制解压大小并拒绝越界路径、设备和链接。使用原始 ID 与提交，勿从包内自行认定身份。

```bash
python3 cicd-1122/code/release-management/handoff.py "$CANDIDATE_DIR" "$PROJECT_ID" "$PIPELINE_ID" "$SOURCE_SHA"
```

`consistent_only` 表示包内哈希、基本报告与输入标识一致。攻击者可连同哈希一起伪造。还要从受控系统核对 SonarQube 任务与最终质量门、扫描内容、SBOM、制品签名和独立验证，拒绝无效或过期结论。不要在有写凭据的任务执行供应商脚本。

只把已核准的隔离演示镜像通过受限身份导入测试仓库。例如在可信的隔离导入主机配置好仅候选区可写的认证后运行以下命令。变量 LAB_REPOSITORY 指向预先登记的测试仓库与服务完整路径，不能由供应商传入。

```bash
skopeo copy --digestfile manifest.digest "docker-archive:$CANDIDATE_DIR/bundle.tar" "docker://$LAB_REPOSITORY:$SOURCE_SHA"
DIGEST=$(cat manifest.digest)
skopeo inspect --format '{{.Digest}}' "docker://$LAB_REPOSITORY@$DIGEST"
```

比对返回值和 manifest.digest。镜像仓库的 manifest 摘要与 bundle.tar 的文件哈希用途不同。按[部署端手册](https://github.com/1056604657/gitops/blob/main/manuals/lab.md)接入隔离 STG。

## 5. 验证边界

本次本地测试范围见[验证记录](results.md)。此前版本跑过五种应用测试与结构校验。Node 本地使用 24，CI 选 22。npm 安装出现过弃用警告，依赖升级和安全扫描仍需处理。CI YAML 通过 GitLab 编辑器 schema 静态校验，未用真实实例跑 CI Lint 和流水线。

本地完成 Go 样例的 Trivy 检查和临时仓库签名，详见[实测记录](results.md)。[在线接口试点](bridge.md)不接受演练结果。真实 GitLab、SonarQube、CCR、Argo CD、Kubernetes、Teams 和数据库尚未联调。管理员单次跳过仅有离线判定测试，未部署真实按钮。
