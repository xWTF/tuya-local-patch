# Tuya Local 设备扩展

为 Home Assistant 的 [Tuya Local](https://github.com/make-all/tuya-local) 集成提供额外的设备配置、实体翻译和图标，支持在现有配置条目中切换设备类型。

本项目为第三方扩展，需配合对应版本的 Tuya Local 使用。

*99.99% vibe coded by public SOTA models from OpenAI / Google / Anthropic at the time of writing. Human guidance, review, physical testing and iteration applied.*

## 支持的设备

| 型号 | 设备类型 | 主要功能 |
| --- | --- | --- |
| Honeywell KJ820F 空气净化器 | [`honeywell_kj820f_airpurifier`](devices/honeywell-kj820f/honeywell_kj820f_airpurifier.yaml) | 9 档风速、运行模式、PM2.5、滤网余量、故障代码 |
| MR-T60 加湿器 | [`mrt60_humidifier`](devices/mr-t60/mrt60_humidifier.yaml) | 3 档雾量、恒湿、温湿度、定时、睡眠、UV、童锁、工作时间重置、故障检测 |

## 兼容性

当前构建基于 [Tuya Local 2026.12.0](https://github.com/make-all/tuya-local/releases/tag/2026.12.0)。该版本要求 Home Assistant 2026.11.0 或更高版本。通过 HACS 安装时，需使用 HACS 2.0.0 或更高版本。

## 构建

需要 Git 和 [uv](https://docs.astral.sh/uv/)。在仓库根目录运行以下命令。首次构建会下载对应版本的上游源码和构建依赖。

```sh
uv run tools/build.py 2026.12.0
```

安装包生成在 `dist/2026.12.0/tuya-local-2026.12.0-overlay.zip`。包内仅包含新增的设备配置和需要覆盖的集成文件。

## 安装

1. 备份 Home Assistant 配置，安装与扩展包版本一致的 Tuya Local。
2. 将扩展包解压到 Home Assistant 配置目录（通常为 `/config/`），合并 `custom_components/` 目录并覆盖同名文件。
3. 重启 Home Assistant，在 Tuya Local 中添加设备并选择上表对应的设备类型。

已有设备可在「设置 → 设备与服务 → Tuya Local」中打开对应条目的「配置」，勾选「修改设备类型」并选择匹配的类型。切换后保留连接参数，移除新类型不再提供的实体。请检查引用这些实体的自动化和仪表盘。

升级 Tuya Local 可能覆盖扩展文件。升级前请确认目标版本兼容，并为该版本重新构建安装包。

## 已知限制

- **MR-T60** 同时写入多个数据点可能导致设备无响应。自动化应逐项执行，等待设备回报后再发送下一条指令。DP 22 的缺水和倾倒保护可独立触发。
- **KJ820F** 的滤网余量和 DP 22 均显示原始数值。滤网单位及故障代码含义尚未确认。

## 测试

构建后可在上游测试环境中验证安装包。默认运行本项目的回归测试和上游翻译检查，添加 `--full` 可运行完整上游测试套件。

```sh
uv run --project .cache/2026.12.0 tools/check.py
uv run --project .cache/2026.12.0 tools/check.py --full
```

## 添加设备

在 [`devices/`](devices/) 下为新型号创建目录，放入设备 YAML 和 `baseline.json`。样本只需包含数据点编号与值，请勿提交设备标识、密钥、网络地址或完整日志。新增的翻译和图标放在 [`i18n/`](i18n/)，相关测试放在 [`tests/`](tests/)。
