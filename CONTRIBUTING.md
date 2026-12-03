# 贡献指南

## 清单规则

一个版本一个目录，目录一旦合并**不可修改**，升级只能新增版本目录。

```text
manifests/<identifier 首字符小写>/<Publisher>/<Extension>/<Version>/extension.json
```

### 命名

| 字段 | 规则 |
|---|---|
| `identifier` | `Publisher.Extension`，只允许一个点；每段 `[A-Za-z0-9]+(_[A-Za-z0-9]+)*` |
| `extension_id` | 与代码中 `@extension` 注册的 id 完全一致；不得与 `reserved-ids.json` 冲突 |
| `version` | `[A-Za-z0-9][A-Za-z0-9._+-]{0,63}`，必须与目录名一致 |
| 安装目录 | `extensions/<identifier>/`，由客户端创建 |

### 清单必填字段

- `identifier`、`extension_id`、`version`
- `display`（至少 `zh-CN`）
- `author`、`license`
- `artifact.url`（HTTPS）、`artifact.sha256`、`artifact.size`
- `compatibility.sra`、`compatibility.extension_api`
- `capabilities`
- `published_at`

示例见 [templates/extension.json](templates/extension.json) 与 [schemas/extension.schema.json](schemas/extension.schema.json)。

### 产物要求

- zip 体积 ≤ 20 MB，解压后 ≤ 100 MB，文件数 ≤ 5000；
- zip 内只有一个顶层目录，名字必须等于 `identifier`；
- 顶层目录内必须包含 `extension.json`，其中 `identifier`/`version`/`extension_id` 与仓库清单一致；
- 不允许绝对路径、`..`、符号链接；
- 不允许 `.exe`、`.dll`、`.pyd`、`.pyc`、`.so`、`.dylib` 和 `__pycache__`；
- 包内引用自己的子模块请使用相对导入（`from . import helper`）；
- `python_dependencies` 必须为空或随包 vendor：SRA 发布版内嵌 Python 没有 pip。

### 发布地址

- 只接受 HTTPS；
- 推荐 GitHub Release 资产；
- 已合并版本的资产**不得删除或覆盖**，否则用户会安装失败。

## PR 检查清单

- [ ] 版本目录是新增的，没有修改旧版本
- [ ] `sha256` 和 `size` 与产物一致
- [ ] `extension_id` 与代码一致，且没有占用内置 id
- [ ] `display` 至少包含 `zh-CN`
- [ ] `capabilities` 如实声明
- [ ] 升级时 `published_at` 不早于上一版本
- [ ] 本地 `python scripts/validate.py <path>` 通过

## 审核与自动合并

- 新扩展需要人工审核；
- 已有扩展的新版本，在发布者一致、权限未扩张、校验通过时可以自动合并；
- 权限扩张、`extension_id` 变更、发布者变更必须人工审核。

## 下架

在对应版本目录新增 `status.json`：

```json
{
  "yanked": true,
  "reason": "该版本存在数据丢失风险"
}
```

客户端默认不选择 yanked 版本，已安装用户会收到升级提示。下架不删除历史。

## 仓库标签

首次启用时需要在 GitHub 仓库创建以下标签，CI 会自动打 `Validation-*`：

`New-Package`、`Update`、`Metadata`、`Validation-Passed`、`Validation-Failed`、
`Needs-Author-Feedback`、`Moderator-Approved`、`Moderator-Rejected`、`Auto-Merge`、
`Publisher-Verified`、`Yank`。
