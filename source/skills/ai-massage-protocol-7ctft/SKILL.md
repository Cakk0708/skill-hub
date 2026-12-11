---
name: ai-massage-protocol-7ctft
description: 检查或修改岭阳 7CTFT 的 5B A6 屏显帧、GBK 编码、正文流、说话人名称、离场清屏和出字节拍。
---

# 岭阳 7CTFT 屏显

读取当前项目的 `docs/protocols/lingyang-7ctft.md` 获取帧布局、状态、黄金帧和节拍。核对实现时，以 `firmware/esp32-s3/main/massage/lingyang/lingyang_text_protocol.*`、`lingyang_text_pacer.*` 及对应主机测试为准。归档流程中的帧示例仅用于追溯其版本。

- 长度是整帧字节数。校验覆盖校验字节之前的所有字节。正文过程帧无 CRLF，结束帧携带 CRLF。
- 状态 `05` 写助手名称，`06` 写用户名称。名称是单独的 GBK 帧，无 CRLF，每条对应正文流首帧前写入一次。状态 `00` 清屏，黄金帧为 `5B A6 06 00 00 07`。L01 待命状态后发送清屏。
- 名称与出字节拍取自 ESP32 固件语言。英文名称为 `user:`、`Jenny:`，中文名称为 `用户：`、`小阳：`。名称帧、正文流和清屏共用显示队列。
- 将协议字段和 GBK 编码保留在 ESP32 岭阳适配层。检查变更时覆盖仅状态、分片、封句、抢占和 UART 黄金字节。
