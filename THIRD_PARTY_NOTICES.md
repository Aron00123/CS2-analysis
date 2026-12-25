# 第三方声明

本仓库只包含自己的代码、文档和截图。下面这些在第一次启动时下载，各自适用原来的许可。

## Python 依赖

| 库 | 用途 | 许可证 |
|---|---|---|
| [awpy](https://github.com/pnxenopoulos/awpy) | 解析 demo、判断视线 | MIT |
| [NumPy](https://numpy.org/) | 数值计算 | BSD-3-Clause 等 |
| [Polars](https://pola.rs/) | 数据表（awpy 的依赖） | MIT |
| [Starlette](https://www.starlette.io/) | 本地服务 | BSD-3-Clause |
| [Uvicorn](https://www.uvicorn.org/) | 本地服务 | BSD-3-Clause |
| [HTTPX](https://www.python-httpx.org/) | 调用 AI 接口 | BSD-3-Clause |
| [python-zstandard](https://github.com/indygreg/python-zstandard) | 解压 demo | BSD-3-Clause |

它们自己的依赖没有逐一列出，安装后可以在 `.venv` 里查看。

## 游戏素材

雷达图、地图碰撞模型、点位范围和坐标表来自 Counter-Strike 2，版权归 Valve Corporation，不适用本仓库的 MIT 许可证。程序从 [awpy-data](https://github.com/pnxenopoulos/awpy-data) 的发布页下载，不在这里再次分发。`docs/images/` 的截图里能看到雷达图，仅用于介绍功能。

Counter-Strike 是 Valve Corporation 的商标。本项目不是 Valve 的产品，也没有得到它的认可或赞助。
