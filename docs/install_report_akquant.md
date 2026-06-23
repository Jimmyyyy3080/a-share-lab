# AKQuant 安装调研报告

## 基本信息

- 项目地址：https://github.com/akfamily/akquant.git
- 本地路径：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/akquant`
- 当前提交：`2dc2fe4d052b778e55c82c36996d88afa3325500`
- 虚拟环境：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/akquant/.venv`
- Python 版本：`Python 3.11.9`
- 安装方式：按 README 推荐，使用 PyPI wheel 安装 `akquant`，并额外安装 quickstart 所需的 `akshare`

## 安装是否成功

成功。

执行过的核心命令：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/akquant
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install akquant akshare
```

安装到的关键版本：

```text
akquant==0.2.41
akshare==1.18.64
numpy==2.4.6
pandas==3.0.3
polars==1.41.2
pyarrow==24.0.0
plotly==6.8.0
```

`pip check` 结果：

```text
No broken requirements found.
```

## 依赖问题

- 安装过程中 PyPI 下载出现过两次网络层重试：
  - `SSLEOFError`
  - `Connection timed out while downloading`
- pip 自动重试/续传后安装成功，没有手工修补依赖。
- AKQuant 当前依赖较新：`numpy 2.4.6`、`pandas 3.0.3`。这和 Sequoia-X 当前环境可能不一致，因此必须继续保持独立虚拟环境。
- 本次没有强行从本地源码 `pip install -e .` 编译。原因是 AKQuant 的本地源码使用 `maturin`/Rust 构建，而 README 明确说明 PyPI wheel 可直接使用、无需 Rust 环境。为避免引入复杂编译问题，本次按 README 的 wheel 路线验证。

## 最小测试是否成功

成功。

按 README quickstart 运行了最小回测流程：

1. 导入 `akquant`、`akshare`。
2. 用 `akshare.stock_zh_a_daily()` 获取 `sh600000` 在 `20250212` 到 `20260212` 的日线数据。
3. 定义 README 中的简单阳线买入、阴线卖出策略。
4. 调用 `aq.run_backtest()`。
5. 调用 `result.report(..., show=False, benchmark=...)` 生成 HTML 报告。

测试结果摘要：

```text
akquant version: 0.2.41
akshare version: 1.18.64
data rows: 249
result type: BacktestResult
trade_count: 62.0
total_pnl: -196.0
total_return_pct: -0.196
report written: quickstart_report.html
```

生成文件：

```text
/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/akquant/quickstart_report.html
```

## 适合放在系统哪一层

AKQuant 更适合放在「研究型回测与实验层」：

- 策略原型回测；
- 因子表达式计算；
- 参数优化；
- 机器学习 walk-forward validation；
- 生成独立回测报告。

它不适合作为第一版每日复盘主链路的基础数据层。你的第一版目标是「A 股每日复盘 + 量化选股 + Hermes 解读 + Word 报告 + Telegram 推送」，当前 Sequoia-X 已经有本地 SQLite K 线库和可跑的策略结果，AKQuant 可以先作为旁路实验工具。

## 是否建议接入第一版工作流

不建议接入第一版主流程。

建议：

- 第一版继续以 Sequoia-X 的 SQLite 历史数据和安全 runner 为主。
- AKQuant 暂时作为 `repos/akquant` 下的独立实验环境。
- 后续如果要接入，优先做「离线回测验证模块」，不要直接进入每日报告主流程。
- 不做自动交易，不做实盘下单，只用于研究和回测。

