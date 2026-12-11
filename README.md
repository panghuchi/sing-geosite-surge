# sing-geosite-surge

可配置的多源规则构建器：读取规则源，经格式适配、合并去重后，生成 Surge 和严格兼容的 Anywhere 订阅文件。每天北京时间 **07:23** 通过 GitHub Actions 更新。

[查看生成的规则与报告](https://github.com/panghuchi/sing-geosite-surge/tree/rules) · [手动运行](https://github.com/panghuchi/sing-geosite-surge/actions)

## 设计思路

**源由配置决定，转换由格式适配器负责，目标文件由统一输出器生成。** 同一种格式的多个源复用同一个适配器；来源不同，不意味着要复制一套转换逻辑。

```text
config.json
  ├─ 源 A：sing-box SRS ───→ SRS 适配器 ───┐
  ├─ 源 B：V2Ray Geosite ──→ DAT 适配器 ───┤
  ├─ 源 C：V2Ray Geosite ──→ DAT 适配器 ───┤
  └─ 其他源：对应格式 ─────→ 对应适配器 ───┘
                                          ↓
                                    统一规则模型
                                          ↓
                                标签筛选与配置聚合 → 按客户端选源、合并、规范化、去重
                                          ↓
                                Surge / Anywhere 独立装配输出
                                          ↓
                         每个客户端、分类生成对应格式的最终规则文件
                         可选 DOMAIN-SET、脚本及来源报告
```

这几层的职责分别是：

| 层 | 职责 | 实现位置 |
| --- | --- | --- |
| 配置 | 声明源地址、格式、目标分类、分类映射和失败策略 | `config.json` |
| 源适配 | 下载并解析特定格式，输出统一规则；不生成 Surge 文件 | `scripts/sources.py`、`scripts/geosite_dat.py` |
| 聚合 | 按标签或成员选择组成总集和厂商集，不写厂商专属分支 | `scripts/aggregation.py` |
| 选源 | 按客户端默认范围和分类覆盖配置选择来源，校验缺失与拼写 | `scripts/source_selection.py` |
| 合并 | 对同一目标分类的统一规则做规范化、合并去重，并记录贡献 | `scripts/merging.py` |
| 装配 | 通过格式注册表分发给独立输出器，生成各客户端产物和报告 | `scripts/exporters.py`、`scripts/surge_renderer.py`、`scripts/anywhere_renderer.py` |
| 发布 | 检查覆盖范围是否回退，再更新 rules 分支 | `scripts/publish.py` |

主流程不硬编码 SagerNet、Loyalsoldier 或 MetaCubeX。Geosite、GeoIP 的 SRS 都复用同一个适配器。增加同格式源只改配置；增加新格式才扩展适配器注册表 `ADAPTERS`，合并与输出逻辑不需要跟着修改。

## 源配置

所有源统一声明在 `config.json` 的 `sources` 数组中。当前包括三个 Geosite 源、两个 GeoIP 源、一个 AI 服务目录源，以及三个 Anywhere 专用补充源：

- SagerNet/sing-geosite：SRS 模板地址。
- Loyalsoldier/v2ray-rules-dat：geosite.dat。
- MetaCubeX/meta-rules-dat：geosite.dat。
- Telegram GeoIP：Loyalsoldier SRS。
- CN GeoIP：SagerNet SRS。
- Anywhere 补充：[ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)、[blackmatrix7](https://github.com/blackmatrix7/ios_rule_script)、[dler-io](https://github.com/dler-io/Rules)，直接读取原始规则列表。
- AI 服务目录：[VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules)，读取原始厂商 YAML，保留正则、进程、IP、ASN 和地区元数据。

### 同一批分类的多个源

下面是配置结构示例，完整范围以仓库的 `config.json` 为准：

```json
{
  "categories": ["netflix", "paypal", "paypal@cn"],
  "strict": true,
  "sources": [
    {
      "id": "sagernet",
      "format": "sing-box-srs",
      "url_template": "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set/geosite-{category}.srs"
    },
    {
      "id": "loyalsoldier",
      "format": "v2ray-geosite",
      "url": "https://raw.githubusercontent.com/Loyalsoldier/v2ray-rules-dat/release/geosite.dat"
    },
    {
      "id": "metacubex",
      "format": "v2ray-geosite",
      "url": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/release/geosite.dat"
    }
  ]
}
```

- `id`：唯一来源标识，用于报告和追踪，不参与转换逻辑判断。
- `format`：选择已注册的格式适配器，目前支持 `sing-box-srs`、`v2ray-geosite`、`provider-yaml-archive`、`classical-rule-list`。
- `url_template`：SRS 或规则列表模板，`{category}` 替换为上游分类名，只下载选中的分类。
- `url`：DAT 整库地址，或单个 SRS、规则列表文件地址。
- `categories`：默认的 Geosite 目标分类；输出时统一命名为 `geosite-分类`。

例如三个源的 Netflix 最终都合并到 **`ruleset/geosite-netflix.list`**，不会为每个源分别生成 Netflix 订阅。更换、增加来源不改变目标文件路径。

### 分类映射与指定目标

源的分类名不一致时，用 `category_map`：

```json
{
  "id": "another-geosite",
  "format": "v2ray-geosite",
  "url": "https://example.com/geosite.dat",
  "category_map": {"category-ai-!cn": "upstream-ai-category"},
  "on_missing": "error"
}
```

默认按同名分类读取。`on_missing` 默认 `error`，缺分类就停止构建；明确允许缺少的源可设为 `skip`，缺失项仍进入报告。

单文件源或需要单独指定输出目标时，用 `targets`。键是目标名，值是上游分类名；有此字段时不使用全局 `categories`：

```json
{
  "id": "telegram-ip",
  "format": "sing-box-srs",
  "url": "https://raw.githubusercontent.com/Loyalsoldier/geoip/release/srs/telegram.srs",
  "targets": {"geoip-telegram": "telegram"}
}
```

固定 SRS URL 只允许对应一个上游分类，模板地址可以对应多个分类。不要用不同的目标名表示同一个预期输出，否则会成为两个分类。

### 新增格式

在 `scripts/sources.py` 的 `ADAPTERS` 中注册读取函数，遵循 `(config, categories, fetch, binary) → (documents, metadata)` 契约：

- `documents`：上游分类名到统一规则文档的映射。
- `metadata`：来源 URL、文件 SHA-256 等追踪信息。
- 文档为 `{"version": 1, "rules": [...]}`；规则字段采用 `domain`、`domain_suffix`、`domain_keyword`、`domain_regex`、`ip_cidr`、`process_name`、`ip_asn`。
- 域名、IP、进程和 ASN 条件分开为独立规则，保留原匹配语义。适配器不得自行输出 Surge 语法。

适配器完成后，配置中指定新 `format` 即可接入同一合并和装配流程。不要在主流程增加按仓库名字判断的分支。

## 合并、去重与失败处理

源按配置顺序合并。按规则类型和内容去重，并统一“精确根域名＋前导点后缀”等等价写法。父子域名覆盖关系未做全部压缩，不同分类之间也保留重叠，便于使用不同策略。

`paypal@cn` 优先读取源中明确的独立分类，否则仅筛选 paypal 内带 cn 属性的条目，不会拿完整 paypal 代替。`aliases` 可创建目标别名；`renames` 用于只保留一个目标名称。当前将内部 `geosite-category-ai-!cn` 重命名为 `geosite-ai-!cn`，不再发布两个重复文件。发布检查只接受内容完全一致的显式重命名，其他缺失仍会阻止发布。

默认严格模式：下载、解析、转换失败或缺少必需分类时不发布；已发布目标消失或无法完整转换时，也保留上一版。空分类清单时 GitHub 工作流跳过构建与发布。

manifest 的 `sources` 记录所有来源及校验值，`categories[*].contributions` 记录各源条目数和新增数量。新增数量是去重后的规则条目数，不等于新增覆盖域名数。`upstream_revision` 是本次全部来源元数据的指纹，不是某一个仓库的提交 SHA。

## Surge 使用

同一分类的 RULE-SET 和 DOMAIN-SET 选一个即可，推荐统一使用 RULE-SET：

```ini
[Rule]
RULE-SET,https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/ruleset/geosite-netflix.list,你的Netflix策略,update-interval=86400
```

DOMAIN-SET 仅在整个分类可完整表示为精确域名和后缀时生成。含 IP、通配符或脚本的分类不会生成对应 DOMAIN-SET，因此两种文件的数量不必一致。

部分域名正则可转为原生 DOMAIN-WILDCARD；其余经兼容性检查的正则通过规则脚本匹配 hostname。**Google、AI、CN、geolocation-cn、geolocation-!cn 当前需要安装并启用 [Regex Support 模块](https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/regex-support.sgmodule)，并启用 Surge 脚本。** 具体依赖以当次报告和 manifest 的 `requires_module` 为准。

模块只注册脚本，不添加路由策略、DNS 或 MITM 设置。脚本不联网、不发 DNS 查询，远程脚本每日检查更新。缺少模块或禁用脚本时，相应分类无法完整匹配。

IP 规则带 `no-resolve`。本项目不推断分类的策略和优先级，需在 Surge 主配置中自行指定。海外 AI 统一订阅 `geosite-ai-!cn.list`，旧的 `geosite-category-ai-!cn.list` 已移除；其他订阅路径保持不变。

## AI 总集与厂商集

仅输出三种范围总集和配置中选择的厂商集，不生成用途分类，也不把上游每个服务都输出成文件：

```text
ruleset/
├── geosite-ai-all.list           # 全部 AI
├── geosite-ai-!cn.list           # 海外 AI，沿用原订阅链接
├── geosite-ai-cn.list            # 国内 AI
├── geosite-ai-openai.list
├── geosite-ai-anthropic.list
├── geosite-ai-google.list
├── geosite-ai-microsoft.list
├── geosite-ai-bytedance.list
└── …配置中选中的厂商
```

厂商文件合并旗下国内和海外服务，不按地区拆文件。例如字节文件同时包含 `bytedance-ai` 和 `bytedance-ai-cn`。国内/海外标签只用于两个范围总集，遵循上游元数据，不根据域名后缀或公司所在地猜测。

当前选择 20 个常用厂商/品牌：OpenAI、Anthropic、Google、Microsoft、字节、阿里、Amazon、Meta、Mistral、DeepSeek、Moonshot、智谱、MiniMax、腾讯、百度、小米、Cursor、Perplexity、Midjourney、Windsurf。其他上游服务也全部进入相应范围总集，但不生成单独文件；新增厂商输出只需要加聚合配置。

新增目录格式适配器 `provider-yaml-archive` 读取压缩包中的 YAML，并产生规则及 `provider`、`scope` 标签。配置使用 `catalog: true` 发现全部服务，`publish: false` 隐藏原始逐服务输出，再通过通用 `aggregations` 投影目标：

```json
{
  "id": "vpsdance-ai",
  "format": "provider-yaml-archive",
  "url": "https://codeload.github.com/VPSDance/ai-proxy-rules/tar.gz/refs/heads/main",
  "catalog": true,
  "publish": false,
  "members_glob": "data/providers/*.yaml",
  "notice_paths": ["LICENSE"]
}
```

聚合配置示例：

```json
{
  "aggregations": [
    {"target": "ai-all", "select": [{"source": "vpsdance-ai"}]},
    {"target": "ai-cn", "select": [{"source": "vpsdance-ai", "where": {"scope": "cn"}}]},
    {"target": "ai-bytedance", "select": [{"source": "vpsdance-ai", "where": {"provider": ["bytedance-ai", "bytedance-ai-cn"]}}]}
  ]
}
```

实际配置还会将旧三源的海外 AI 规则纳入全部总集，并将目录中的海外服务补入原来的 `category-ai-!cn` 目标；最终统一输出为 `geosite-ai-!cn.list`。上述片段仅演示字段，不替代完整配置。

`select` 支持来源通配符、显式 `categories` 和标签 `where`（值可以是字符串或列表），多个选择器取并集。聚合读取原始源快照，彼此不形成隐式依赖；选择结果为空时停止发布。新增上游服务自动进入全部及对应地区总集，厂商输出组合通过配置维护。

规则模型同时保留上游进程与 ASN 条目；进程名区分大小写，不按域名方式小写化。某些进程规则只对相应客户端平台有效。目录源默认包含其共享第三方依赖，例如支付或统计服务；如果不需要，可在该源配置 `exclude_groups: ["Third-Party"]`，不要把这些域名误认为厂商独占域名。许可证随产物保留在 `licenses/vpsdance-ai/LICENSE`。

将厂商规则放在 AI 总集前面，以允许单独指定策略。包含正则的 AI 分类仍需启用前述 Regex Support 模块；添加新分类后应更新模块。

## 执行与验证

GitHub 每天北京时间 **07:23** 自动运行，可能延迟。也可在 Actions → Update Surge rules → Run workflow 手动执行。规则发布到 `rules` 分支，`status.json` 记录检查时间。

本地需要 Python 3.9+、`requirements.txt` 中的依赖和 [官方 sing-box 1.14.4](https://github.com/SagerNet/sing-box/releases/tag/v1.14.4)：

```sh
python3 -m pip install -r requirements.txt
python3 scripts/convert.py --config config.json --output dist --sing-box /path/to/sing-box
python3 -m unittest discover -s tests -v
```

不需要再手动 clone SagerNet 或传入 `--source`。全部来源从配置读取。输出目录必须不存在，避免覆盖旧产物；`--workers` 控制目标转换并发。JavaScript 差分测试需要 Node，GitHub 工作流安装 Node 22。

产物包括 `ruleset/`、可选的 `domainset/`、正则脚本与模块、`manifest.json`、检查状态及报告。报告提供每个目标的下载链接和模块依赖。

数据及测试样本保留各上游授权要求。格式依据：[V2Ray protobuf](https://github.com/v2fly/v2ray-core/blob/master/app/router/routercommon/common.proto)、[Surge 域名规则](https://manual.nssurge.com/rules/domain.html)、[规则脚本](https://manual.nssurge.com/scripting/rule.html)。数据来源：[SagerNet/sing-geosite](https://github.com/SagerNet/sing-geosite)、[Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat)、[MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat)、[SagerNet/sing-geoip](https://github.com/SagerNet/sing-geoip)、[Loyalsoldier/geoip](https://github.com/Loyalsoldier/geoip)。


## Anywhere Proxy 严格输出

来源和聚合逻辑共用，按客户端选源后分别合并、严格转换：

```text
来源适配 → 统一规则 → 分类聚合 → 客户端选源、合并去重 → 输出器注册表
                                         ├─ Surge：ruleset/、domainset/、正则脚本
                                         └─ Anywhere：anywhere/*.arrs
```

Anywhere **不作为新数据源**，也不从 Surge `.list` 二次反向解析；`scripts/anywhere_renderer.py` 直接消费统一规则。新增其他客户端格式时，在 `scripts/exporters.py` 注册具有 `validate_options`、`render`、`finalize` 接口的输出器即可，源和聚合逻辑不需要改动。`convert.convert` 保留为原 Surge 转换函数的兼容入口。

### 配置与严格性的含义

```json
{
  "outputs": {
    "surge": {"mode": "native", "on_incompatible": "error"},
    "anywhere": {"mode": "strict", "on_incompatible": "report", "max_rules": 100000}
  }
}
```

- `mode: strict`：只输出能等价表达完整分类的文件；不会把精确域名扩大为后缀，不会静默丢掉正则、进程或 ASN。Anywhere 目前只实现 strict 模式。
- `on_incompatible: report`：不兼容的**整个分类**不生成 `.arrs`，在报告中列出原因、数量和样例；其他兼容分类及 Surge 正常生成。
- `on_incompatible: error`：任一分类不兼容就阻止整次构建，不输出半成品。
- `max_rules`：单个 `.arrs` 最多 100000 条，可配置更小值；超过时无损拆为 `_01.arrs`、`_02.arrs` 等。导入该分类时必须订阅所有分片，并给它们设置相同策略。

这是**各分类匹配条件**的严格转换，不保证不同客户端的全局优先级、策略或网络行为完全相同。策略在 Anywhere 中指定，文件不写入强制直连或代理目标。

### 能力及安全消冗

依据当前产品路由文档及实际 `RoutingRuleType`/导入器实现，使用以下四种编号：

| 类型 | .arrs 编号 | 处理 |
| --- | --- | --- |
| IPv4 CIDR | 0 | 规范化并合并等价的地址区间 |
| IPv6 CIDR | 1 | 规范化并合并等价的地址区间 |
| 域名后缀 | 2 | 保留根域名及子域名匹配语义 |
| 域名关键词 | 3 | 保留子串匹配 |

精确域名、仅子域名后缀、域名正则、进程、ASN 没有相应原生类型。以下情况可证明等价，因此不会误判为不兼容：

- 精确域名已被同集后缀或关键词覆盖，可以安全省略。
- 精确根域名与 `.example.com` 子域名后缀同时存在，可等价合成 `2, example.com`。
- 子域名后缀已被同集更上层的后缀覆盖，可以省略。
- 父后缀覆盖的子后缀和重复 IP 区间可以压缩，不改变匹配范围。

除此之外，遇到不能表达的条件就拒绝该分类；不会把正则近似改成关键词，也不会输出看似完整的残缺规则。规则仓库 README 对进程支持的描述与产品代码存在差异，目前以实际枚举和解析器为准，进程条件拒绝转换。

### 文件、报告与发布保护

例如：

```text
anywhere/geosite-telegram.arrs
anywhere/geoip-telegram.arrs
anywhere/geosite-paypal@cn.arrs
```

可将 Raw URL 作为 Anywhere 规则订阅导入，随后在应用中指定策略。最终可用分类以 `rules` 分支报告中 `anywhere` 一节为准；**不能假设 Surge 有某分类，Anywhere 就一定也有**。原始 Geosite 集合的44个分类中，13个可等价表达；现为8个额外分类配置独立来源，预计可用21个，最终数量取决于当天上游内容。其余分类继续报告不兼容。

`manifest.json` 保留原有 Surge 顶层字段，并新增 `outputs.surge`、`outputs.anywhere`。每种格式有独立的成功/失败数量和分类状态；Anywhere 成功项的 `files` 列出全部文件/分片，失败项的 `issues` 记录条件类型、条数和样例。`status.json` 同时记录两种格式的计数。

发布器会检查已成功发布的 Anywhere 分类：如果后续变成不兼容或消失，阻止本次发布，保留旧版，避免静默撤掉已有订阅。初次就不支持的分类仅进入报告，不影响其他分类。源下载、解析和 Surge 严格转换失败仍阻止发布。

测试覆盖精确域名不能扩大匹配、前导点语义、关键词覆盖、IP区间压缩、分片完整性、双格式隔离及发布回退保护。新增输出器后，还用同一份真实源数据对比原 Surge 输出，规则与脚本字节保持一致，并通过 Surge CLI 离线配置检查。Anywhere 尚未进行客户端实机导入验证。

格式依据：[Anywhere 官方路由文档](https://github.com/NodePassProject/Anywhere/blob/main/Documentations/Routing.md)、[实际规则枚举](https://github.com/NodePassProject/Anywhere/blob/main/Shared/Models/RoutingRule.swift)、[导入解析器](https://github.com/NodePassProject/Anywhere/blob/main/Anywhere/Views/Pages/Routing/RoutingRuleParser.swift)。参考规则示例：[Google.arrs](https://raw.githubusercontent.com/chikacya/anywhere-rules/main/rules/common/Google.arrs)。


## Anywhere 显示名称与图标

`.arrs` 通过 `name`、`icon-light`、`icon-dark` 头字段显示名称和图标。配置中的 `presentation` 独立于规则源和匹配内容，例如：

```json
{
  "presentation": {
    "defaults": {
      "icon_light": "assets/icons/globe-dark.png",
      "icon_dark": "assets/icons/globe-light.png"
    },
    "targets": {
      "geosite-reddit": {
        "name": "Reddit",
        "icon_light": "assets/icons/reddit.png",
        "icon_dark": "assets/icons/reddit.png"
      },
      "geosite-ai-!cn": {"name": "Global AI"}
    }
  }
}
```

当前全部目标使用英文显示名称，例如 `Reddit`、`Telegram`、`PayPal CN`、`All AI`、`Global AI`、`China AI`。订阅文件名及 URL 不变。浅色/深色主题可分别配置；没有专属图标时使用默认的 Globe 图标。每个分片都带有相同图标及带序号的显示名称。

图标以 PNG 保存在仓库，构建时校验格式、尺寸、CRC及256KiB上限，再以 Base64 内嵌到 `.arrs`。构建和客户端导入都无需访问外部图标服务。`scripts/presentation.py` 编译元数据，输出器只接收编译结果；匹配规则、严格兼容判断和 Surge 文件不受影响。

资源来自 [Homarr Dashboard Icons](https://github.com/homarr-labs/dashboard-icons)，原始地址、SHA-256和大小记录在 `assets/icons/SOURCES.json`；授权保存在 `assets/icons/LICENSE`，发布时同步到 `licenses/dashboard-icons/`。品牌图标的相关权利归各自权利人。

**已安装订阅的更新行为：**当前 Anywhere 刷新操作会同步图标和规则，但不会覆盖已有名称。刷新订阅即可获取图标；旧名称需要在客户端手动修改，或删除旧条目后使用原 URL 重新导入。重新导入后请恢复该条目的策略设置，避免同时保留两份相同订阅。此行为依据 [客户端刷新实现](https://github.com/NodePassProject/Anywhere/blob/main/Shared/Operations/RoutingRuleSetOperations.swift)。


## 按客户端选择来源

源适配器只负责读取原格式；`scripts/source_selection.py` 只负责客户端选源；合并器负责去重；输出器独立检查是否可以严格表达。没有按厂商或源仓库名称编写特殊逻辑。

源配置的可选 `outputs` 限定适用客户端，不填则供所有客户端使用。输出配置的 `source_overrides` 按**最终目标标签（重命名后）**指定来源 ID 列表：它替换该客户端该分类的默认来源集合，而不是追加。列表可包含多个源，仍按全局源配置顺序合并去重。未配置覆盖的分类沿用所有适用来源。未知来源、拼错目标、来源不适用或缺少目标文档均报错，不会回退到其他源。

```json
{
  "sources": [{
    "id": "acl4ssr",
    "format": "classical-rule-list",
    "url_template": "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Ruleset/{category}.list",
    "targets": {"google": "Google"},
    "outputs": ["anywhere"]
  }],
  "outputs": {
    "surge": {"on_incompatible": "error"},
    "anywhere": {
      "mode": "strict",
      "on_incompatible": "report",
      "source_overrides": {"geosite-google": ["acl4ssr"]}
    }
  }
}
```

以上是字段示例，应合并进现有配置。Surge 继续使用原有完整来源；Anywhere 当前覆盖如下：

| 目标 | Anywhere 来源 | 上游分类 |
| --- | --- | --- |
| geosite-google | ACL4SSR | Google |
| geosite-microsoft | ACL4SSR | Microsoft |
| geosite-github | ACL4SSR | Github |
| geosite-disney | ACL4SSR | DisneyPlus |
| geosite-ai-openai | ACL4SSR | OpenAi |
| geosite-ai-anthropic | ACL4SSR | Claude |
| geosite-steam | blackmatrix7/ios_rule_script | Steam |
| geosite-netflix | dler-io/Rules | Netflix |

**严格等价是相对于各客户端选定的来源集合，不代表 Anywhere 与 Surge 覆盖范围相同。**例如 ACL4SSR Claude 当前仅两个后缀，dler Netflix 当前仅七个后缀；GitHub 来源包含较宽的关键词规则，这也是该上游本身的语义。不会把这些列表宣称为完整 Geosite 的等价替代。后续补源可直接修改配置。

`classical-rule-list` 支持固定 `url` 或 `url_template`，严格解析策略无关的 DOMAIN、DOMAIN-SUFFIX、DOMAIN-KEYWORD、DOMAIN-REGEX、IP-CIDR、IP-CIDR6、IP-ASN、PROCESS-NAME。精确域名仍是精确域名，不会改成后缀；正则、进程、ASN 保留至输出器判断。未知条件、逻辑表达式、附带策略或非法选项都会停止构建；仅允许 IP/ASN 行带 `no-resolve` 解析提示，统一模型保留地址匹配条件，解析行为由客户端配置决定。不会读取本项目生成的 Surge 产物作为源。

每个输出的 `manifest.outputs[client].categories[tag].contributions` 记录实际来源、上游 URL、SHA-256 和去重数量，`source_selection` 表示 `default` 或 `override`；生成报告也逐分类显示所用来源。顶层 `categories` 仍兼容原 Surge 清单。任何已发布分类退化为不兼容时，原有发布保护会阻止整次更新。

参考上游：[ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)、[blackmatrix7](https://github.com/blackmatrix7/ios_rule_script)、[dler-io](https://github.com/dler-io/Rules)。
