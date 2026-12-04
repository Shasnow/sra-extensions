# manifests

每个扩展版本一个目录：

```text
manifests/<identifier 首字符小写>/<Publisher>/<Extension>/<Version>/extension.json
```

新增版本请参考 [CONTRIBUTING.md](../CONTRIBUTING.md)，不要修改已经合并的版本目录。

可选的 `status.json` 与 `extension.json` 放在同一版本目录，用于标记 yank 或废弃。
