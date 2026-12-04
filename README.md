# SRA Extensions

StarRailAssistant（SRA）的扩展索引仓库。

这里只存放**清单**，不存放扩展源码。扩展由作者在自己的仓库开发和发布，本仓库负责校验清单、生成客户端读取的索引。

## 仓库结构

```text
manifests/<identifier 首字符小写>/<Publisher>/<Extension>/<Version>/extension.json
schemas/extension.schema.json
reserved-ids.json
scripts/validate.py
scripts/generate_index.py
scripts/submit.py
scripts/upload_r2.py
templates/extension.json
templates/extension-repo/          # 扩展仓库模板（示例代码 + 发布工作流）
```

`manifests/` 的路径由清单里的 `identifier` 决定，首字符目录一律小写：

```text
identifier = Shasnow.HelloWorld
version    = 1.0.0
-> manifests/s/Shasnow/HelloWorld/1.0.0/extension.json
```

## 提交扩展

1. 在作者仓库完成开发（可从 [`templates/extension-repo/`](templates/extension-repo/) 开始），发布**不可变** Release，准备 zip 直链；
2. 生成清单草稿（推荐交互式，按提示逐项填写）：

   ```bash
   python scripts/submit.py --interactive
   ```

   脚本会下载产物、计算 sha256/大小，并从压缩包内的 `extension.json` 推断可用的默认值。
   也可以一次性传参：

   ```bash
   python scripts/submit.py \
     --url https://github.com/<owner>/<repo>/releases/download/<tag>/<file>.zip \
     --identifier <Publisher>.<Extension> \
     --extension-id <ExtensionId> \
     --version <version> \
     --author <author> \
     --license <SPDX> \
     --name "<显示名>" \
     --description "<简介>"
   ```

3. 按提示把生成的 `extension.json` 放到对应版本目录；
4. fork 本仓库并提 PR，等待 CI 校验和人工审核。

完整规则见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 本地校验

```bash
pip install jsonschema

# 校验全部清单（会下载产物并校验哈希）
python scripts/validate.py --all

# 只校验指定文件，跳过下载（调试用）
python scripts/validate.py manifests/.../extension.json --skip-download

# 生成索引
python scripts/generate_index.py --output dist/index.json
```

## 安全

扩展是进程内 Python 代码，安装后拥有与 SRA 相同的用户权限。提交前请阅读 [SECURITY.md](SECURITY.md)。

## 许可

本仓库的脚本与文档采用与主仓库一致的许可；扩展清单中的 `license` 由扩展作者负责声明。
