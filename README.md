# CS2 复盘

把 CS2 demo 拖进来，它会告诉你这场输在哪、该练什么。

程序先从录像里算出枪法、道具、死因、补枪、经济和站位，再让 DeepSeek（或任何兼容 OpenAI 格式的接口）写成教练式复盘。它在你自己的电脑上运行，不填 API 密钥也能用除 AI 以外的全部功能。

![总览页：比分带、和全场 10 人的对比、主要死因](docs/images/overview.webp)

> A local CS2 demo review tool: drop in a `.dem`, get aim, utility, trade, economy and positioning analysis, a 2D replay, and an optional LLM-written coaching report whose claims cite events that the program checks. The interface is in Simplified Chinese.

## 能做什么

| 功能 | 说明 |
|---|---|
| **AI 复盘** | 找出最该改的问题，写明怎么改、怎么练。每条结论都附上录像里的依据，点一下就看回放 |
| **关键决策** | 每场挑 3 到 5 个影响胜负的时刻，先问你怎么打，再揭晓敌人在哪、你当时做了什么 |
| **对照职业** | 和同图、同侧、同点位的职业 demo 比开局的站位、道具和时机，可以左右并排播放 |
| **带飞与背锅** | 个人输出和团队贡献分开打分，先认职责再评价，也能拿录像检验你对队友的看法 |
| **2D 回放** | 走位、视角、道具、开枪和下包，按回合和击杀跳转 |
| **数据分析** | 预瞄、急停、反应、连射、每颗道具的效果、每次死亡的原因、每回合经济 |
| **导出 PDF** | 一键把一场比赛的精华整理成 A4 文件：问题和改法、关键决策、死因、本队功过和逐回合摘要 |
| **作业与趋势** | 把问题设成作业，以后每场自动检查，连续两场达标就毕业 |

| AI 复盘 | 2D 回放 |
|---|---|
| ![AI 复盘：每个问题都有表现、改法、练法和依据](docs/images/ai-review.webp) | ![2D 回放：残局 1 打 3](docs/images/replay.webp) |
| **关键决策** | **死亡分析** |
| ![关键决策：答题前只显示当时看得见的敌人](docs/images/decision.webp) | ![死亡分析：你死在哪、击杀时站在哪](docs/images/deaths.webp) |

截图用的是一场公开的职业比赛，昵称换成了假的；AI 复盘那张是照着这场的真实事件手写的示例，不是模型输出。更多功能见[功能介绍](docs/功能介绍.md)。

## 开始使用

需要 Python 3.11 到 3.14（推荐 3.13，64 位），支持 Mac 和 Windows。

1. 点本页的 **Code → Download ZIP** 并解压，或者：

   ```bash
   git clone https://github.com/Aron00123/CS2-analysis.git
   ```

2. Mac 双击「启动-Mac.command」，Windows 双击「启动-Windows.bat」。第一次会自动安装依赖，并从 GitHub 下载约 50 MB 地图素材。
3. 浏览器会自动打开页面，把 demo 拖进去。
4. 想用 AI 复盘，到「设置」填 API 密钥。用默认模型，一场估算约 $0.1–0.3，由接口服务商收取。

系统拦截、换电脑、解析失败等问题，见[使用说明](docs/使用说明.md)。

## 数字可信吗

- **数字由代码计算，AI 只负责解读。** AI 的结论要引用录像里的事件编号，程序会核对编号、人物和数字，对不上就标出来。
- **核对有限度。** 程序能查出处，查不了判断对不对，最后还要你自己看回放。
- **推算会写明是推算。** 预瞄偏差、反应时间、死因、职责和胜率影响都有误差，算法见[指标说明](docs/指标说明.md)。

## 隐私

- 服务只监听本机（127.0.0.1），demo 和比赛记录都留在你的电脑上。
- 只有你点了 AI 功能，才会把整理后的比赛事实发给你填的接口。默认先把昵称换成 P1 到 P10；你自己写的问题和补充也会一起发送。
- API 密钥只存在本机的 `config.json`，没有加密，别把这个文件发给别人。

## 已知限制

- Windows 只在自动测试里跑过安装和启动，还没有在真机上完整用过。
- 完美世界天梯和 5E 的 demo 没有专门测过；Nuke 等双层地图没用真实对局验证过。
- 「对照职业」目前只比开局 45 秒左右，参考样本要自己拖入职业 demo 来攒。
- CS2 大更新后可能暂时解析失败，要等解析库 [awpy](https://github.com/pnxenopoulos/awpy) 更新。

## 参与开发

没有构建步骤：后端是 Python，前端是原生 JS。先看[开发说明](docs/开发说明.md)和[贡献指南](CONTRIBUTING.md)。

## 致谢和许可

代码用 [MIT 许可证](LICENSE)。demo 解析靠 [awpy](https://github.com/pnxenopoulos/awpy)，地图素材来自 [awpy-data](https://github.com/pnxenopoulos/awpy-data)。

雷达图和地图模型的版权归 Valve，不在本仓库里，也不适用 MIT。本项目和 Valve、DeepSeek 没有关联。详见[第三方声明](THIRD_PARTY_NOTICES.md)。
