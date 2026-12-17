# sing-geosite-surge

可配置的多源规则构建器：读取 sing-box SRS、V2Ray Geosite、AI 服务目录和规则列表，生成 **Surge** 与 **Anywhere Proxy** 订阅。Surge 每分类选取单一来源，Anywhere 多源合并补全。GitHub Actions 每天北京时间 **07:23** 更新，产物托管在 `rules` 分支。

[生成规则与转换报告](https://github.com/panghuchi/sing-geosite-surge/tree/rules) · [配置](config.json) · [运行记录／手动更新](https://github.com/panghuchi/sing-geosite-surge/actions)

## 使用

### Surge

同一分类的 RULE-SET、DOMAIN-SET 选一个即可，推荐 RULE-SET：

```ini
[Rule]
RULE-SET,https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/ruleset/geosite-netflix.list,Netflix,update-interval=86400
```

将 `Netflix` 换成自己的策略名。DOMAIN-SET 只在整个分类都能表达为精确域名和后缀时生成，因此文件数量不必与 RULE-SET 相同。

部分正则转为 `DOMAIN-WILDCARD`，其余通过兼容性检查后生成规则脚本。报告标有 SCRIPT 或 manifest 含 `requires_module` 的分类，须安装并启用 [Regex Support 模块](https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/regex-support.sgmodule)，同时启用 Surge 脚本。新增脚本分类后同步更新模块。模块只注册脚本，不添加路由策略、DNS 或 MITM 设置；脚本不联网、不查询 DNS，远程脚本每日检查更新。IP 规则带 `no-resolve`。

Surge 专用的 [direct-extra.list](https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/ruleset/direct-extra.list) 每天从配置中的 CN Additional 和 wwqgtxx Direct 两份 MRS 域名集重新生成。精确域名与后缀保留各自的匹配语义，重复和已覆盖的条目会去除。可将以下规则放在明确走代理的规则之后、`FINAL` 之前。

```ini
RULE-SET,https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/ruleset/direct-extra.list,DIRECT,extended-matching
```

### Anywhere Proxy

在客户端导入已生成文件的 Raw URL，再指定策略，例如：

```text
https://raw.githubusercontent.com/panghuchi/sing-geosite-surge/rules/anywhere/geosite-telegram.arrs
```

文件自带英文名称和浅色／深色图标，不写入强制直连或代理策略。超过单文件上限时拆为 `_01.arrs`、`_02.arrs` 等，必须导入所有分片并设置相同策略。可用文件以当次转换报告为准，Surge 有某分类不代表 Anywhere 一定有。

Anywhere 当前将精确域名转为后缀，并跳过不支持的条件；报告标明覆盖不完整的分类及遗漏，不能视为与 Surge 完全等价。两个客户端的策略、优先级和 DNS 行为由各自主配置决定。本项目只生成规则；Anywhere 尚未进行客户端实机导入验证。

## 规则范围与产物

全局 `categories` 维护普通分类，覆盖国内／海外服务、Apple、Microsoft、Google、YouTube、Telegram、Netflix、Disney、HBO、Reddit、GitHub、Steam、PayPal 等；支持 `@cn` 属性分类，另有 CN、Telegram GeoIP。具体范围以 [config.json](config.json) 为准。

AI 输出三个总集和配置选中的厂商集，不按用途重复分类：

| 目标名 | 范围 |
| --- | --- |
| `geosite-ai-all` | 全部 AI |
| `geosite-ai-!cn` | 海外 AI，替代旧 `geosite-category-ai-!cn` |
| `geosite-ai-cn` | 国内 AI |
| `geosite-ai-{vendor}` | 厂商／品牌，如 `openai`、`anthropic`、`google`、`bytedance` |

当前选择20个厂商／品牌，其他目录服务仍进入相应总集。国内／海外标签遵循上游元数据；厂商集包含旗下国内和海外服务，不再按地区拆分。建议将厂商规则放在总集前，以便分别指定策略。

| 产物 | 内容 |
| --- | --- |
| `ruleset/*.list` | Surge RULE-SET |
| `domainset/*.list` | 可完整表达的 Surge DOMAIN-SET |
| `scripts/`、`regex-support.sgmodule` | 正则匹配脚本及注册模块 |
| `anywhere/*.arrs` | Anywhere 规则及必要分片 |
| `manifest.json`、`README.md` | 来源、转换结果、下载链接和兼容性报告 |
| `status.json` | 发布时记录的检查时间、来源指纹和各客户端计数（含部分覆盖分类数） |
| `licenses/` | 上游数据、图标的授权与来源声明 |

文件名取决于目标分类，增加来源不会为同一分类创建另一套订阅链接，也不会自动补进采用 `first` 模式的 Surge 文件。内容未变的文件不会产生 Git 内容差异，旧提交时间不代表未检查更新。

## 设计与来源

```text
配置来源 → 格式适配 → 统一规则 → 配置聚合
                               ↓
                  按客户端选源 → 合并、规范化、去重
                               ↓
                   Surge / Anywhere 独立输出器
                               ↓
                    兼容性报告 → 发布回退检查
```

源只负责提供数据，适配器按格式复用，聚合与输出不包含厂商专属分支。统一模型保留域名、后缀、关键词、正则、IP、进程和 ASN；转换策略由各客户端输出器决定。

| 配置中的来源 | 内容／格式 |
| --- | --- |
| [SagerNet/sing-geosite](https://github.com/SagerNet/sing-geosite) | Geosite SRS，包括额外映射的 Anthropic |
| [Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat) | Geosite DAT |
| [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) | Geosite DAT |
| [SagerNet/sing-geoip](https://github.com/SagerNet/sing-geoip)、[Loyalsoldier/geoip](https://github.com/Loyalsoldier/geoip) | CN、Telegram GeoIP SRS |
| [VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules) | AI 原始厂商 YAML 目录 |

两端共用源配置，但选源方式不同：Surge 每个分类只使用一个可用来源，普通 Geosite 优先 SagerNet，全部／国内 AI 总集显式使用 VPSDance，厂商集使用对应单源，GeoIP 使用各自单一 SRS 来源；Anywhere 合并所有适用的完整来源。不为兼容性换成精简列表。Anywhere 直接消费统一模型，不读取本项目生成的 Surge 文件。

## 配置

所有源、分类、聚合、客户端和显示信息均在 [config.json](config.json) 声明。以下片段说明字段，应合并进现有配置。

### 来源和分类映射

```json
{
  "id": "telegram-ip",
  "format": "sing-box-srs",
  "url": "https://raw.githubusercontent.com/Loyalsoldier/geoip/release/srs/telegram.srs",
  "targets": {"geoip-telegram": "telegram"},
  "on_missing": "error"
}
```

| 字段 | 含义 |
| --- | --- |
| `id`、`format` | 唯一来源 ID、已注册适配器；支持 `sing-box-srs`、`v2ray-geosite`、`provider-yaml-archive`、`classical-rule-list` |
| `url`／`url_template` | 固定地址或含 `{category}` 的模板；固定 SRS／列表地址只允许一个上游分类，下载使用 HTTPS |
| 全局 `categories` | 默认目标分类，默认读取各源同名分类 |
| `category_map` | 对默认分类指定不同的上游名字：目标名 → 上游名 |
| `targets` | 完整指定该源的目标映射，替代全局分类范围；如 `ai-anthropic` → `anthropic` |
| `on_missing` | 默认 `error`；`skip` 允许缺分类并记录。SRS 仅将404视为缺失，列表读取失败不跳过 |
| `catalog`、`publish` | `catalog: true` 发现目录全部成员；`publish: false` 隐藏原始逐服务输出，仍可参与聚合 |
| `outputs` | 可选客户端名称列表，限制源适用范围；不填则适用于所有客户端 |

DAT 的 `paypal@cn` 等分类优先读取明确的独立分类，否则按基础分类的属性筛选。规则列表适配器接受 DOMAIN、DOMAIN-SUFFIX、DOMAIN-KEYWORD、DOMAIN-REGEX、IP-CIDR、IP-CIDR6、IP-ASN、PROCESS-NAME；未知条件、逻辑表达式、附带策略或非法选项均报错。IP／ASN 行可带 `no-resolve` 提示，统一模型保留地址条件，实际解析行为由客户端决定。

### 目录与聚合

AI 目录源使用 `members_glob: "data/providers/*.yaml"` 选择成员，`notice_paths: ["LICENSE"]` 保留授权。默认包含共享第三方依赖，可用 `exclude_groups: ["Third-Party"]` 排除；共享域名不代表厂商独占。

```json
{
  "aggregations": [
    {"target": "ai-all", "select": [{"source": "vpsdance-ai"}]},
    {"target": "ai-cn", "select": [{"source": "vpsdance-ai", "where": {"scope": "cn"}}]},
    {"target": "ai-bytedance", "select": [{"source": "vpsdance-ai", "where": {"provider": ["bytedance-ai", "bytedance-ai-cn"]}}]}
  ]
}
```

选择器支持来源通配符、显式 `categories` 和标签 `where`（字符串或列表），多个选择器取并集。聚合读取原始源快照，不形成隐式聚合链；空选择报错。新增目录服务自动进入相应总集，新增厂商文件只改聚合配置。

### 客户端选源与输出

```json
{
  "outputs": {
    "surge": {"mode": "native", "source_mode": "first", "on_incompatible": "error"},
    "anywhere": {"mode": "domain-suffix", "source_mode": "merge", "on_unsupported": "skip", "on_incompatible": "report", "max_rules": 100000}
  }
}
```

`source_mode: first` 按全局源配置顺序取该分类第一个有文档的来源，不与后续源合并；`source_mode: merge`（默认）合并所有适用来源。Surge 默认使用 `first`，通过 `source_modes` 为 `direct-extra` 单独启用 `merge`。Anywhere 使用 `merge`，而两个 MRS 源通过 `outputs` 限定为 Surge。这里指跨源选择，同一源内的配置聚合和去重仍正常执行。

如需按客户端指定来源，在相应输出配置增加 `source_overrides`，例如 `{"geosite-google": ["source-a", "source-b"]}`。键为重命名后的最终标签，值替换该分类的默认来源集合；来源集合按配置顺序排列，再应用该客户端的 `source_mode`。未知来源、目标拼写错误、来源不适用或缺少目标文档均报错，不回退。当前 Surge 为全部／国内 AI 总集指定 VPSDance，避免误取只包含海外分类的 SagerNet 聚合；Anywhere 未配置覆盖。

`aliases` 额外输出别名；`renames` 更名并移除旧目标；`output_paths` 自定义输出文件基名；`publish_base_url` 指定生成链接的根地址。当前将 `geosite-category-ai-!cn` 重命名为 `geosite-ai-!cn`，避免重复文件。

### Anywhere 转换边界

| 条件／选项 | 行为 |
| --- | --- |
| IPv4、IPv6、域名后缀、关键词 | 分别使用 `.arrs` 编号 `0`、`1`、`2`、`3` |
| `mode: strict` | 不扩大精确域名；配合 `on_unsupported: error` 保持完全等价转换 |
| `mode: domain-suffix` | 当前配置；精确域名转为完整域名的后缀匹配，额外匹配其子域名，不扩大成父域名 |
| 仅子域名后缀 | 有精确根域名或其他覆盖条件时等价合并，否则按 `on_unsupported` 处理 |
| `on_unsupported: skip` | 当前配置；跳过不可表达的正则、进程、ASN、仅子域名后缀等条件，生成其余规则并报告完整跳过清单 |
| `on_unsupported: error` | 默认值；存在不可表达的条件时拒绝整个分类 |
| `on_incompatible: report`／`error` | 无可输出规则或整类转换失败时，报告并不生成该分类／阻止整次构建 |
| `max_rules` | 每文件1～100000条，默认100000；超出后无损分片 |

例如 `servd-anthropic-website.b-cdn.net` 转为后缀后，可匹配它本身及其子域名，不匹配其他 `b-cdn.net` 域名。`domain-suffix` 模式不保证与原精确匹配完全等价。文件头说明转换策略，报告和 manifest 的 `transformations.exact_domain_to_suffix` 记录需要扩大的域名。跳过项逐类型列出数量和完整内容，写入 manifest 的 `skipped.counts`、`skipped.values`；`skipped_rules` 为总数，`coverage: partial` 表示有条件未输出。所有条件都不支持时不生成空文件。

两种模式均消除已被同集后缀／关键词覆盖的域名规则，压缩等价 IP 区间。`source_rules = rules + skipped_rules + redundant_rules_removed`，分别统计规范化输入、输出、跳过和冗余压缩。输出条数可能少于源条目数；条数不等于覆盖范围。若两个客户端选择不同来源，覆盖也可能不同。

### 名称与图标

`presentation.defaults` 配置默认图标，`presentation.targets` 按最终标签覆盖 `name`、`icon_light`、`icon_dark`；完整示例见配置文件。当前名称统一使用英文，三个 AI 总集使用[官方 AI.arrs 中的紫色图标](https://raw.githubusercontent.com/chikacya/anywhere-rules/main/rules/common/AI.arrs)；China Domains（含全部分片）和 China IP 使用 [ChinaIP.arrs 的图标](https://raw.githubusercontent.com/chikacya/anywhere-rules/main/rules/common/ChinaIP.arrs)；海外服务 `geosite-geolocation-!cn` 使用 [GFW.arrs 的图标](https://raw.githubusercontent.com/chikacya/anywhere-rules/main/rules/common/GFW.arrs)；其他无专属图标的分类使用 Globe。

图标为本地 PNG，构建时校验格式、CRC、尺寸及256KiB上限，再以 Base64 内嵌到每个 `.arrs` 分片，无需客户端访问外部图标服务。品牌图标来自 [Homarr Dashboard Icons](https://github.com/homarr-labs/dashboard-icons)，AI、中国及海外服务分类图标从上述参考规则原样提取；各自的授权／来源声明随产物发布。

Anywhere 当前刷新订阅会更新规则和图标，保留已有名称。旧名称需手动修改或删除后重新导入，再恢复策略，详见[客户端刷新实现](https://github.com/NodePassProject/Anywhere/blob/main/Shared/Operations/RoutingRuleSetOperations.swift)。

## 更新、验证与失败保护

Actions → **Update Surge rules** → **Run workflow** 可手动运行。定时任务为 `23 23 * * *`（UTC），即北京时间次日07:23，GitHub 调度可能延迟；相关代码、配置和资源推送到 `main` 也会触发构建。源码保存在 `main`，产物发布到 `rules`。

本地需要 Python 3.9+、项目依赖、[sing-box 1.14.4](https://github.com/SagerNet/sing-box/releases/tag/v1.14.4)，JavaScript 差分测试需要 Node（CI 使用22）：

```sh
python3 -m pip install -r requirements.txt
python3 scripts/convert.py --config config.json --output dist --sing-box /path/to/sing-box
python3 -m unittest discover -s tests -v
```

启用 `mihomo-domain-mrs` 源时，需将 Mihomo 1.19.35 加入 PATH。

输出目录必须不存在；`--workers` 控制目标合并并发。无需手动克隆上游。CI 先测试再构建、发布；空分类清单跳过生成与发布。

- 下载、解析、必需分类缺失及配置错误会停止构建；未知、反向或无法保留语义的逻辑条件不会静默丢弃。
- 合并按类型和内容去重，规范化等价写法；进程和正则保留大小写。不同分类保留重叠，便于指定不同策略。
- 原子构建避免半成品；已发布成功的分类若消失或变为不兼容，阻止整次发布并保留旧版。Surge 显式更名还须证明文件内容相同。
- `manifest.outputs[client].categories[tag]` 记录状态、文件／分片、依赖、实际来源及贡献；失败项有 `issues`，生成项含适用的转换与跳过记录。`status: complete` 和输出层的 `complete` 计数表示成功生成文件，覆盖是否完整另看 `coverage`；`with_skipped` 统计有遗漏的生成分类。顶层 `categories` 保留 Surge 兼容接口。
- `contributions` 记录上游 URL、SHA-256、原始规范化条目数和新增条目数；`source_selection` 区分默认与覆盖来源，`source_mode` 记录单源选择或多源合并。`upstream_revision` 是来源元数据指纹，不是某一仓库的提交 SHA。检查时间见发布后的 `status.json`。

## 扩展与格式依据

新增同格式来源只改配置；新增格式在 [sources.py](scripts/sources.py) 的 `ADAPTERS` 注册 `(config, categories, fetch, binary) → (documents, metadata)`，输出统一规则及来源信息。聚合、选源、合并分别由 [aggregation.py](scripts/aggregation.py)、[source_selection.py](scripts/source_selection.py)、[merging.py](scripts/merging.py) 处理。新增客户端在 [exporters.py](scripts/exporters.py) 注册实现 `validate_options`、`render`、`finalize` 和兼容性异常接口的输出器，发布检查由 [publish.py](scripts/publish.py) 统一处理。

格式依据：[V2Ray Geosite protobuf](https://github.com/v2fly/v2ray-core/blob/master/app/router/routercommon/common.proto)、[Surge 域名规则](https://manual.nssurge.com/rules/domain.html)、[Surge 规则脚本](https://manual.nssurge.com/scripting/rule.html)、[Anywhere 路由文档](https://github.com/NodePassProject/Anywhere/blob/main/Documentations/Routing.md)、[Anywhere 规则枚举](https://github.com/NodePassProject/Anywhere/blob/main/Shared/Models/RoutingRule.swift)及[导入解析器](https://github.com/NodePassProject/Anywhere/blob/main/Anywhere/Views/Pages/Routing/RoutingRuleParser.swift)。数据与图标保留各上游授权要求。
