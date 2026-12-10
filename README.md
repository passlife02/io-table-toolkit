# io-table-toolkit · PLC 点表校验与 SCL 生成

<p align="center">
<b>把 PLC 点表（Excel / CSV）变成可直接导入博途的 SCL 源文件、给安装班组的接线清单，以及一份逐行指出问题的校验报告。</b>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License">
  <img src="https://img.shields.io/badge/version-1.0.0-green.svg" alt="Version">
  <img src="https://img.shields.io/badge/python-3.9%2B-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/deps-none-success.svg" alt="No dependencies">
  <img src="https://img.shields.io/badge/tests-103%20passed-brightgreen.svg" alt="Tests">
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg" alt="Platform">
</p>

## 项目是什么

一个零依赖的命令行工具，输入一张现场点表（Excel `.xlsx` 或 CSV），输出三样东西：

1. **SCL 源文件**：UDT 类型 + 优化访问的 DB + 可选绝对地址映射 FC，博途里「从源生成块」一步导入
2. **接线清单 CSV**：发给安装班组或直接打印
3. **校验报告 Markdown**：12 条规则逐行检查，带地址占用矩阵

面向 **PLC 工程师、电气设计、现场调试**：把「抄点表、搭 DB、对地址」这些重复劳动变成命令，把容易出错的地方提前挡住。

## 为什么开发这个项目

现场点表是一张 Excel：几十行、十几列，人工抄进博途变量表，再手搭 DB，再对着图纸逐点核对地址。四类错误最常见，而且都是「错在 Excel 里、炸在调试时」：

1. **地址冲突**：两个人各加一个点都写了 `I0.4`，直到现场两个信号互相打架
2. **类型不符**：`DI` 写成了 `INT`，编译能过、运行不对
3. **量程漏填**：模拟量只写 `IW64`，没写 `4~20mA` 对应多少工程量，HMI 上只能看裸数字
4. **位号不能当变量名**：`2#泵`、`启动按钮`、`TYPE` 抄进博途直接报错，返工一遍

人工核对无法保证每次都不漏，而这些问题一旦留到现场，返工成本是分钟级变小时级。

## 项目目标

1. **错在导入前**：12 条规则在生成前把问题挡下来，报的是 **Excel 行号**，`Ctrl+G` 直接跳过去改
2. **产物可评审**：发 SCL 文本而不是二进制工程，能进 Git、能 diff、能 Review
3. **零部署成本**：`git clone` 完直接跑，不需要 `pip install`、不需要外网

## ✨ 核心功能

| 功能 | 描述 |
|---|---|
| 点表解析 | CSV / XLSX；表头不必在第一行（前 15 行自动定位），多工作表自动挑中点表那张 |
| 列名别名 | 「位号 / 符号名 / TAG」「地址 / 绝对地址 / PLC 地址」等常见叫法都能认 |
| 校验 | 12 条规则：地址格式、位号合法性、重复、区不匹配、地址重叠、量程、单位、缺名 |
| SCL 生成 | UDT 类型 + 优化访问 DB（符号寻址，加点不挪位）+ 可选映射 FC（绝对地址搬运） |
| 接线清单 | CSV，含分区、位号、名称、类型、地址、单位、备注 |
| 校验报告 | Markdown，含统计、错误表、警告表、地址占用矩阵 |
| CI 友好 | 退出码有语义：0 通过 / 1 校验未过 / 2 读文件或用法错误 |

## 运行效果

```console
$ pointtool check examples/points-bad.csv
[E003] 第 3 行 SB1_Start：位号重复：SB1_Start（首次出现在第 2 行）
[E002] 第 4 行 2BAD：位号不能直接当变量名：位号只能由字母、数字、下划线组成，且不能以数字开头
[E004] 第 6 行 LT_Red：DO 不能挂在 I 区（只允许 Q 区）
[E006] 第 7 行 PE1_Feed：DI 必须是 BOOL，现在是 INT
[E005] 第 10 行 AI_Press：地址与第 8 行 AI_Temp 重叠（IW64 / IW64）
[E002] 第 13 行 TYPE：位号不能直接当变量名：位号与 SCL 关键字冲突：TYPE
[W007] 第 9 行 AI_Humid：模拟量没有工程量程，接线清单能生成，但换算要你手填

共 12 点 | 错误 8 | 警告 2
结论：先把错误改掉，否则导入后要返工
```

```console
$ pointtool gen examples/points.csv --out out --with-map
生成 out\UDT_IO.scl
生成 out\DB_IO.scl
生成 out\wiring.csv
生成 out\FC_IO_Map.scl
生成 out\report.md

32 点 | 错误 0 | 警告 0 | 输出目录 out
```

生成的 SCL 片段：

```scl
TYPE "UDT_IO"
VERSION : 0.1
   STRUCT
      SB1_Start : Bool;                       // I0.0 · 启动按钮 SB1 · 塔机安全区
      PE1_Feed : Bool;                        // I0.4 · 工位1 入料光电 · 环境监测区
      AI_VFD_Current : Int;                   // IW64 · 变频器输出电流反馈 · 产线调试区 · A
   END_STRUCT;
END_TYPE
```

`--with-map` 额外生成绝对地址映射，**不依赖变量表先建好**：

```scl
      "DB_IO".SB1_Start := %I0.0;
      %Q0.0 := "DB_IO".VFD_Enable;
      "DB_IO".AI_VFD_Current := INT_TO_REAL(%IW64) * 0.000362 + (0);      // 0~27648 → 0~10A
      %QW80 := REAL_TO_INT(("DB_IO".AO_VFD_Speed - (0)) / 50 * 27648.0);  // 0~50Hz → 0~27648
```

校验报告里的地址占用矩阵：

```
`I` 区（● 已用，· 空闲）

| 字节 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | ● | ● | ● | ● | ● | ● | ● | ● |
| 1 | ● | ● | ● | ● | ● | ● | ● | ● |
| 2 | · | · | · | · | · | · | ● | ● |
| 128 | ● | ● | ● | ● | ● | ● | ● | ● |
```

（`IW64` 对应字节 128–129，所以矩阵从 2 直接跳到 128——这是 S7 的地址规则，不是 bug。）

## 技术栈

| 技术 | 用途 |
|---|---|
| Python 3.9+（标准库） | 全部实现，无第三方依赖 |
| `zipfile` + `xml.etree` | 直接读 `.xlsx`，不引入 openpyxl / pandas |
| `csv` | 点表读取与接线清单写出 |
| `argparse` | 子命令式 CLI（`points` / `check` / `gen`） |

## 环境要求

- Python 3.9 及以上
- 无网络要求、无第三方包
- 生成物用于博途（TIA Portal）导入时，需 S7-1200 / S7-1500 工程

## 安装与运行

```bash
git clone https://github.com/passlife02/io-table-toolkit.git
cd io-table-toolkit

# 1. 先看表认对没有
python -m pointtool points examples/points.csv

# 2. 校验
python -m pointtool check examples/points.csv

# 3. 生成
python -m pointtool gen examples/points.csv --out out --with-map
```

不需要安装、不需要虚拟环境。

## 用法

| 命令 | 作用 | 关键参数 |
|---|---|---|
| `pointtool points <file>` | 把点表打印成对齐的表，确认解析正确 | — |
| `pointtool check <file>` | 只校验，不生成 | `--json` 供脚本消费；`--lenient` 有错误也返回 0 |
| `pointtool gen <file>` | 生成 SCL / 接线清单 / 报告 | `--out` 输出目录；`--udt` `--db` `--fc` 改名；`--with-map` 加映射 FC；`--force` 有错误也生成 |

退出码：`0` 没问题，`1` 校验没过，`2` 读文件或用法错误——可直接挂 CI。

## 项目结构

```
io-table-toolkit/
├── pointtool/
│   ├── model.py      地址、信号类型、点模型；地址重叠折算到位
│   ├── reader.py     CSV / XLSX 读取，表头定位，列名别名，量程与单位兜底
│   ├── rules.py      12 条校验规则、统计、地址占用矩阵
│   ├── generator.py  SCL（UDT / DB / 映射 FC）、接线 CSV、报告 Markdown
│   └── cli.py        points / check / gen
├── tests/            103 条用例（含真实 xlsx 结构、地址重叠边界）
├── examples/         32 点正常表 + 12 点故意写错的表
└── docs/             设计说明、真实输出
```

## ⚙️ 配置说明

点表格式：必需三列 **位号 / 地址 / 信号类型**，其余可选，缺了不报错，只是生成物里少点东西。

| 列 | 认得的叫法 |
|---|---|
| 位号 | 位号 / 符号名 / 变量名 / TAG / 符号 |
| 名称 | 名称 / 点位名称 / 中文名 / 设备 / 用途 / 描述 |
| 信号类型 | 信号类型 / 类型 / IO 类型 / 信号 |
| 地址 | 地址 / 绝对地址 / PLC 地址 / 寄存器地址 |
| 量程 | 原始量程 / 工程量程 / 测量范围（也可写成一列 `0~27648`） |

两个现场实测结论：

- **表头不用在第一行**：工具在前 15 行里找「像表头的那一行」，上面压着合并大标题、编制人不影响。
- **Excel 多张表也没关系**：挨个表试，直找到像点表的那张——现场文件常把「说明」放第一张、「点表」放第二张。该能力用一份 4 个工作表的真实点表（32 点）验证过。

## 校验规则

| 编号 | 级别 | 规则 |
|---|---|---|
| 001 | E | 地址为空或格式不认识（`I0.0` / `QW80` / `MW100` 之外都算） |
| 002 | E | 位号不能直接当 SCL 变量名：非法字符、数字开头、超 23 字符、与关键字冲突 |
| 003 | E | 位号重复 |
| 004 | E | 信号类型与地址区不匹配（DI→I、DO→Q、AI→I/M、AO→Q/M） |
| 005 | E | 地址重叠（BOOL 按位、INT 16 bit、REAL 32 bit，跨区不算） |
| 006 | E | 数据类型与信号类型不匹配（DI/DO 必须 BOOL） |
| 007 | E/W | 工程量程写反（E）或没写（W） |
| 008 | W | 模拟量缺原始量程，按 0~27648 处理 |
| 009 | W | 模拟量缺单位 |
| 010 | W | 缺中文名（注释里只有位号，现场看不懂） |
| 011 | W | 序号重复 |
| 012 | W | 位号前缀与信号类型不一致（`AQ_` / `OA_` 这类笔误；`SB` / `PE` / `SQ` 等设备缩写不参与判断） |

`E` 挡生成，`W` 只提示；规则编号写进报告，改哪条、为什么改都有据可查。

## 运行测试

```console
$ python -m unittest discover -s tests -q
Ran 103 tests in 0.226s
OK
```

覆盖范围：地址解析与越界、BOOL/INT/REAL 重叠边界、表头在第 3 行的表、GBK 编码 CSV、列名别名、从备注捞量程、12 条规则正反例、SCL 类型与初值、CLI 退出码与生成物。

## 设计取舍

- **不用 openpyxl / pandas**：现场电脑装不了包、没有外网。读 xlsx 只需 `zipfile` + `xml.etree`，真用到特性只有「单元格是字符串还是数字」一条，为此引入几 MB 依赖不划算。
- **发 SCL 文本，不发 `.ap17` 工程**：文本能进 Git、能 diff、能评审；工程是二进制，出事没人看得懂。
- **报 Excel 行号，不报「第几个点」**：改表的人手上是 Excel，不是 Python 列表。
- **优化访问的 DB**：按符号寻址，加一个点不会把已有地址整体挪位——这是现场最怕的事。
- **`E` 挡生成、`W` 不挡**：工地的表永远填不满，全挡住等于没人用。

## 已知限制

- 只支持 S7-1200/1500 的 `I` / `Q` / `M` 区；DB 区（优化访问后本不该用绝对地址）未支持。
- 不做 EPLAN 图、不做端子排编号——那是画图软件的活。
- 地址重叠只在本文件内判断，跨表（另一个分区点表）不检查。
- `xlsx` 合并单元格只保留左上角值，够用但不完美。
- 模拟量换算按线性；热电偶、流量开方等非线性换算需在程序里补。

## 路线图

**已完成**

- CSV / XLSX 解析、表头自动定位、列名别名
- 12 条校验规则、统计与地址占用矩阵
- SCL（UDT / DB / 映射 FC）、接线清单、Markdown 报告
- 退出码语义化，可挂 CI
- 103 条单元测试

**计划中**

- `--template` 导出博途变量表格式，跳过 SCL
- 跨表合并校验（多个分区点表一起查重叠）
- 生成 HMI 画面变量（WinCC Unified 标签）
- 中文位号 → 拼音缩写建议（`启动按钮SB1` → `SB1_Start`）

## 贡献指南

欢迎提交 Issue 与 Pull Request：

1. 新增规则请同时补「命中」与「不命中」两个用例
2. 提交前运行 `python -m unittest discover -s tests -q`，确保 103 条全部通过
3. 提交信息使用 `feat:` / `fix:` / `docs:` / `chore:` 前缀

## License

[MIT](LICENSE) © 2026 passlife02

## ⭐ 支持项目

如果这个项目对你有帮助，欢迎 Star、分享或提交改进建议。

- **Issues**：报告 bug、补充现场点表格式
- **Discussions**：PLC 点表规范与博途导入实践
