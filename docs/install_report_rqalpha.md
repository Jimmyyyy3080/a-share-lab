# RQAlpha 安装调研报告

## 基本信息

- 项目地址：https://github.com/ricequant/rqalpha.git
- 本地路径：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/rqalpha`
- 当前提交：`745d81cf11c7f620f1aec7f7b1447b26796f79be`
- 虚拟环境：`/Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/rqalpha/.venv`
- Python 版本：`Python 3.11.9`
- 安装方式：本地 clone 源码后，使用 editable 安装：`pip install -e .`

## 安装是否成功

成功。

执行过的核心命令：

```bash
cd /Users/chenliangyuan/Desktop/ai-butler/a-share-lab/repos/rqalpha
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -e .
```

安装到的关键版本：

```text
rqalpha==6.1.5
rqrisk==1.0.13
numpy==1.26.4
pandas==2.3.3
h5py==3.16.0
matplotlib==3.10.9
statsmodels==0.14.6
```

`pip check` 结果：

```text
No broken requirements found.
```

## 依赖问题

- 安装成功，无 broken requirements。
- `rqrisk` 从源码包构建 wheel，构建成功。
- RQAlpha 在 Python 3.11 下约束 `numpy < 2.0.0`，最终安装 `numpy 1.26.4`。这和 AKQuant 的 `numpy 2.4.6` 不兼容，因此必须保持独立虚拟环境。
- 完整股票回测通常需要 RQAlpha data bundle，README 中也介绍了 RQData/数据本地化服务。未下载 bundle，未配置 rqdatac。
- RQAlpha README 明确强调非商业使用限制；后续如果扩大用途，需要单独核实授权边界。

## 最小测试是否成功

成功。

README 中直接给出的可运行命令是 Mod 管理命令，本次执行：

```bash
.venv/bin/rqalpha mod list
```

输出摘要：

```text
rqalpha version: 6.1.5
+----------------------+----------+
| name                 | status   |
|----------------------+----------|
| sys_accounts         | enabled  |
| sys_simulation       | enabled  |
| sys_progress         | enabled  |
| sys_risk             | enabled  |
| sys_analyser         | enabled  |
| sys_scheduler        | enabled  |
| sys_transaction_cost | enabled  |
+----------------------+----------+
```

说明：

- CLI 可用。
- 内置 Mod 能正常加载。
- 没有运行完整行情回测，因为那需要 data bundle 或外部数据配置；本次遵守「不要强行修复杂问题」原则。
- 没有做自动交易、模拟实盘接入或实盘下单。

## 适合放在系统哪一层

RQAlpha 更适合放在「专业回测/模拟撮合/策略验证层」：

- 对候选策略做标准化回测；
- 验证资金曲线、交易成本、风控、调仓逻辑；
- 后续如果有稳定 data bundle，可作为严肃回测引擎；
- 不建议直接承担每日复盘报告生成。

它不适合作为 Sequoia-X 的数据同步替代品，也不适合第一版直接进入 Telegram/Word 报告链路。

## 是否建议接入第一版工作流

不建议接入第一版主流程。

建议：

- 第一版仍以 Sequoia-X 的本地 SQLite、离线选股结果、Hermes 解读和报告输出为主。
- RQAlpha 保持在 `repos/rqalpha` 下作为独立回测研究环境。
- 后续如果接入，先做单独的「策略候选回测验证」脚本，并明确 data bundle 来源。
- 不做自动交易，不做实盘下单，不连接券商接口。

