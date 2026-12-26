# 百度云内网构建与 Dockerfile 标准

[首页](../README.md) · [取固定版本](../COPY.md) · [镜像清单](../code/intranet/images.json) · [站点参数](../code/intranet/site.example.json) · [GitLab 联调](bridge.md)

**适用范围**　v0.11-lab 的五个 Linux amd64 示例。按百度云不能访问境外站点设计。即使以后 Runner 在机房，也沿用白名单。示例域名 .invalid 故意不可用。内部地址、账号、证书、配置和制品不得回传公共仓库。

## 一　Dockerfile 验收

CI 先测试和编译，传递 image/ 制品，再用 BuildKit 单独封装运行镜像。这样运行层不需要编译工具链，也不用重复下载构建依赖。新服务也可以采用受管多阶段构建，每个阶段都要单独评审来源与网络。

| 服务 | 运行镜像 | 允许打包的内容 |
|---|---|---|
| Java | Temurin JRE | app.jar |
| Go | scratch | CGO 关闭的静态 api。默认没有 CA、时区库、Shell，业务访问 HTTPS 前要补受管证书或换审核过的最小基础镜像 |
| Python | Python slim | wheel 与带哈希的 requirements.txt。只从只读挂载目录安装，不访问索引 |
| Node.js | Node slim | dist 和生产 node_modules。带原生扩展时核对 CPU、ABI 和 libc |
| Vue | Nginx Alpine | dist 与 nginx.conf。环境配置运行时挂载 |

- 除 scratch 外，基础镜像和 CI 作业镜像均按仓库与 SHA-256 摘要锁定。禁止 latest、构建时联网安装系统包、远程 ADD、私自引入外部 Dockerfile 前端。定期重新扫描、升级、复测和更新摘要。
- 使用非 root 10001:10001、8080、数组形式 ENTRYPOINT 和 OCI revision 标签。Kubernetes 负责就绪与存活探针。验证只读根目录、临时卷和最小权限。禁止把口令、私钥、.env、仓库凭据放入镜像层或构建参数。
- 打包上下文只传 image/，Dockerfile.dockerignore 再限制输入。外部 CI 模板校验两个文件的 SHA-256。只允许运维维护模板和固定版本。审阅的是打包规则，仍要独立验证制品来源、内容和测试结果。镜像标签不能证明来源。
- 默认 STG 与 PRD 推进同一摘要，运行配置由目标环境提供。遗留项目写配置进镜像时，不能只比较 Git 提交就自动上生产。本试点不放行未经验证的替换包。

## 二　先备齐内网资源

建议 operation PLF 或机房维护只读的公共基础制品。若跨账号无法访问，将审核通过的同一批内容分发到项目 PLF。应用镜像仍进各自项目 CCR。STG 和 PRD 节点只取各自获准的制品。无需打通不同项目的业务网。

| 位置 | 要提前准备的内容 |
|---|---|
| CCR | 按清单导入 10 种基础及工具镜像。另备与实际 Runner **版本、架构、发行版**一致的 helper 镜像，及实际使用的 Argo CD、GitLab、系统组件和安装包。清单不涵盖整套基础设施 |
| 内部依赖仓库 | Maven 全部插件和传递依赖，npm 两份锁对应的完整包，PyPI 对应目标平台的 wheels，Go 模块代理和原始签名校验库镜像。支持内部仓库或经批准的离线导入，不配置公网兜底 |
| 扫描与质量 | 同一 CCR 命名空间提前同步 trivy-db:2 与 trivy-java-db:1，保留 OCI 类型，验证仓库兼容性。限制写权限，登记来源、摘要和更新时间。内网 SonarQube 配齐分析器、插件、JRE 和质量门 |
| 交付与验证 | 内网 GitLab、GitOps、制品存储、CA、DNS、时间同步、签名服务、Kustomize、kubeconform 和本地 schema。Teams 默认关闭，确需通知时经批准的内部消息网关转发 |

由获准的导入端准备上游内容，或接收审核过的离线包。清单的 source 仅供核对来源，云上构建只读 internal。导入前检验来源、签名和漏洞，留存审批及校验值。传输镜像时保留索引及全部平台，例如在有授权且可达两端的制品导入区使用以下命令。输入源用 仓库@sha256摘要，目标用 内网仓库:标签。

```bash
skopeo copy --all --preserve-digests "docker://$SOURCE_BY_DIGEST" "docker://$TARGET_BY_TAG"
skopeo inspect --raw "docker://$TARGET_BY_TAG" | sha256sum
```

结果与清单中 @sha256: 后的值逐项比对，差异未复核前停止。隔离网可分两段以 OCI 目录转运，保留索引和签名材料，入库后再比对。禁止用云上 Runner 临时下载补缺。

Trivy 离线分析会限制在线依赖解析。示例仍执行漏洞和密钥扫描、SBOM 与独立复扫。数据库同步时效需由平台另设门禁和告警，接入前做断供、过期和异常包验证。示例尚未提供数据库新鲜度的独立强制校验。

## 三　手工配置

1. 用获准的中转方式将[两个固定版本](../COPY.md)带入内网。保留干净原件，在副本中修改。先核对 [site.example.json](../code/intranet/site.example.json) 各字段和路径尾部斜线。
2. 替换 ci-templates、demo-projects、release-management/bridge/supply.py 和 intranet/images.json 内的 ccr.example.invalid/platform。只改内网前缀，保持镜像名和摘要。业务镜像用控制端 config.example.json 中单独的 registry 设置。
3. 在 Java 的 ci-settings.xml 配置 mirrorOf=*，将 Maven 指到内部聚合库。Node 和 Vue 同时改 verify.sh 与 package-lock.json 中的包地址，保留 integrity。Python 修改 verify.sh 的索引，保留哈希和仅 wheel 限制。Go 修改 GOPROXY 和 GOSUMDB 的 HTTPS 地址，保留 sum.golang.org 校验身份，不增加 direct。内部校验服务须能提供原始签名数据。XML 命名空间、npm 资助链接不代表下载请求。
4. 逐个服务目录运行 `sha256sum Dockerfile Dockerfile.dockerignore`，由运维复核差异，再更新相应 ci-templates/服务名.yml 中 PINNED 的两行。禁止在业务流水线内根据当前文件动态生成期望值。统一 LF 换行。按照[联调手册](bridge.md)设置强制外部模板，禁止供应商覆盖模板、Runner 和作业变量。
5. 配置 Runner 的 helper_image、默认镜像和 allowed_images，禁用不必要的 services。明确 Runner 拉取作业镜像、BuildKit 拉取基础镜像、Trivy 拉取数据库、CCE 节点拉取应用镜像四种身份。分别配置 CA 和最小只读权限。发布端独立持有应用仓写权限。不得关闭 TLS 校验。
6. Runner、执行容器、构建守护进程、扫描器与集群节点默认拒绝外部出口，按实际需要放行内部服务。检查对象存储重定向、代理、DNS、IPv6 和 CI 缓存。禁用不受控代理与继承的额外包源。Runner 镜像白名单不约束 Dockerfile 的 FROM。构建网络 none 只约束 RUN，测试和插件仍可能主动联网。

## 四　用工具生成副本

工具可代替第 2 至 4 步的批量替换。仅在可信、干净的原始代码根目录运行，不读取生产凭据。先在仓库外建受限目录，按实际域名填写 hosts 和各路径。hosts 只做字符串检查，需自行核实内网解析和访问边界。

```bash
cd cicd-1122/code
python3 tools/intranet.py
mkdir -m 700 ../../private-lab
cp intranet/site.example.json ../../private-lab/site.json
# 在内网编辑 ../../private-lab/site.json 并复核
python3 tools/intranet.py --site ../../private-lab/site.json --out ../../private-lab/deploy
```

目标必须是新目录。审阅 deploy 里的文件，再按模块导入内网 GitLab。工具不会联网、推送、同步镜像或修改集群。它只生成模板、服务、发布模块和清单。控制端 GitLab、Sonar、业务仓、项目和集群参数仍须单独配置，其他 .invalid 地址不得直接启用。

## 五　隔离验收

1. 从干净 Runner 开始清空本次测试的依赖和镜像缓存，关闭公网，保留内网。跑五个服务的 verify.sh、质量门、打包、扫描、复扫和 STG 拉取。核对 DNS、防火墙、CCR、对象存储及包仓日志，确认没有境外请求或回退。
2. 在隔离副本中分别撤掉一个包、基础镜像和漏洞库。用全新缓存重试，应在相应步骤失败。改动 Dockerfile 或其忽略文件，打包前必须失败。核验任何失败都无法生成可发布候选。
3. 按[本地演练](lab.md)验证只读运行、健康、就绪、版本和首页。再在独立测试集群验证滚动更新、失败恢复和告警。未通过前不接生产。
