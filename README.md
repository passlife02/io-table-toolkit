# io-table-toolkit

**把 PLC 点表（Excel / CSV）变成能直接导入博途的 SCL 源文件、给安装班组的接线清单、以及一份逐行指出问题的校验报告。**

零第三方依赖，`git clone` 完直接跑，不需要 `pip install`。

![tests](https://img.shields.io/badge/tests-103-brightgreen)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![deps](https://img.shields.io/badge/third--party_deps-0-lightgrey)
![license](https://img.shields.io/badge/license-MIT-black)

---

## 这解决什么问题

现场点表长这样：一张 Excel，32 行、11 列，人工抄进博途变量表，再手搭 DB，再对着图纸核对地址。
四件事最容易出事，而且都是"错在 Excel 里、炸在调试时"：

1. **地址冲突**——两个人各自加了一个点，都写了 `I0.4`，谁都没发现，直到现场两个信号互相打架；
2. **类型不符**——`DI` 点写成了 `INT`，导入后编译过、运行不对；
3. **量程漏填**——模拟量只写了 `IW64`，没写 `4~20mA` 对应多少工程量，HMI 上只能看裸数字；
4. **位号不能当变量名**——`2#泵`、`启动按钮`、`TYPE`，抄进博途直接报错，返工一遍。

这个工具把这些检查变成命令，把重复劳动变成生成：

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

注意报的是**Excel 里的行号**——不是"第几个点"。拿着这份输出，在表格里直接 `Ctrl+G` 跳到那一行改，不用对号。

## 三个产物

```console
$ pointtool gen examples/points.csv --out out --with-map
生成 out\UDT_IO.scl
生成 out\DB_IO.scl
生成 out\wiring.csv
生成 out\FC_IO_Map.scl
生成 out\report.md

32 点 | 错误 0 | 警告 0 | 输出目录 out
```

**① SCL 源文件**（博途 → 外部源文件 → 从源生成块，一步导入）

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

DB 用优化访问（`S7_Optimized_Access := 'TRUE'`），按符号寻址、不生成绝对偏移——以后点表加一行，已有程序不用跟着改。

`--with-map` 额外生成 `FC_IO_Map`，用绝对地址做搬运，**不依赖变量表先建好**：

```scl
      "DB_IO".SB1_Start := %I0.0;                 // I0.0 · 启动按钮 SB1 · 塔机安全区
      %Q0.0 := "DB_IO".VFD_Enable;                // Q0.0 · 变频器使能 · 产线调试区
      "DB_IO".AI_VFD_Current := INT_TO_REAL(%IW64) * 0.000362 + (0);   // 0~27648 → 0~10A
      %QW80 := REAL_TO_INT(("DB_IO".AO_VFD_Speed - (0)) / 50 * 27648.0);  // 0~50Hz → 0~27648
```

**② 接线清单 CSV**（发给安装班组，或直接打印）

```csv
序号,分区,位号,名称,信号类型,数据类型,地址,单位,备注
1,塔机安全区,SB1_Start,启动按钮 SB1,DI,BOOL,I0.0,,常开 按下为 1
31,产线调试区,AI_VFD_Current,变频器输出电流反馈,AI,INT,IW64,A,4~20mA 对应 0~27648
```

**③ 校验报告 Markdown**（进 Git，评审时能看、能 diff）

报告里有概览统计、错误表、警告表，还有一张**地址占用矩阵**——哪里还没用一眼就看见：

```
`I` 区（● 已用，· 空闲）

| 字节 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | ● | ● | ● | ● | ● | ● | ● | ● |
| 1 | ● | ● | ● | ● | ● | ● | ● | ● |
| 2 | · | · | · | · | · | · | ● | ● |
| 128 | ● | ● | ● | ● | ● | ● | ● | ● |
```

（`IW64` 对应字节 128–129，所以矩阵会从 2 直接跳到 128——这是 S7 的地址规则，不是 bug。）

## 快速开始

```bash
git clone https://github.com/passlife02/io-table-toolkit.git
cd io-table-toolkit

# 1. 先看看表认对没有
python -m pointtool points examples/points.csv

# 2. 校验
python -m pointtool check examples/points.csv

# 3. 生成
python -m pointtool gen examples/points.csv --out out --with-map
```

不需要安装，不需要虚拟环境，Python 3.9+ 即可。

## 命令

| 命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `pointtool points <file>` | 把点表打印成对齐的表，确认解析正确 | — |
| `pointtool check <file>` | 只校验，不生成 | `--json` 输出给别的脚本用；`--lenient` 有错误也返回 0 |
| `pointtool gen <file>` | 生成 SCL / 接线清单 / 报告 | `--out` 输出目录；`--udt` `--db` `--fc` 改名字；`--with-map` 加映射 FC；`--force` 有错误也生成 |

退出码有语义，能直接挂 CI：`0` 没问题，`1` 校验没过，`2` 读文件或用法错误。

## 校验规则

| 编号 | 级别 | 规则 |
| --- | --- | --- |
| 001 | E | 地址为空，或格式不认识（`I0.0` / `QW80` / `MW100` 之外都算） |
| 002 | E | 位号不能直接当 SCL 变量名：非法字符、数字开头、超过 23 字符、与关键字冲突 |
| 003 | E | 位号重复 |
| 004 | E | 信号类型与地址区不匹配（DI→I、DO→Q、AI→I/M、AO→Q/M） |
| 005 | E | 地址重叠（BOOL 按位、INT 16 bit、REAL 32 bit，跨区不算） |
| 006 | E | 数据类型与信号类型不匹配（DI/DO 必须 BOOL） |
| 007 | E/W | 工程量程写反（E）或没写（W） |
| 008 | W | 模拟量缺原始量程，按 0~27648 处理 |
| 009 | W | 模拟量缺单位 |
| 010 | W | 缺中文名（注释里只有位号，现场看不懂） |
| 011 | W | 序号重复 |
| 012 | W | 位号前缀与信号类型不一致（`AQ_` / `OA_` 这类笔误；`SB`/`PE`/`SQ` 等设备缩写不参与判断） |

`E` 挡生成，`W` 只提示。规则编号会写进报告，改哪条、为什么改，有据可查。

## 点表格式

必需三列：**位号 / 地址 / 信号类型**。其余可选，缺了不报错，只是生成物里少点东西。

列名认别名，现场各家叫法不同也能认：

| 列 | 认得的叫法 |
| --- | --- |
| 位号 | 位号 / 符号名 / 变量名 / TAG / 符号 |
| 名称 | 名称 / 点位名称 / 中文名 / 设备 / 用途 / 描述 |
| 信号类型 | 信号类型 / 类型 / IO 类型 / 信号 |
| 地址 | 地址 / 绝对地址 / PLC 地址 / 寄存器地址 |
| 量程 | 原始量程 / 工程量程 / 测量范围（也可写成一列 `0~27648`） |

**表头不用在第一行**：工具会在前 15 行里找"像表头的那一行"，所以上面压着合并的大标题、编制人那一行，都不影响。

**Excel 有多张表也没关系**：会挨个表试，直到找到像点表的那一张——现场文件常把「说明」放第一张、「点表」放第二张。这一点是拿一份 4 个工作表的真实点表（32 点）验证过的。

## 项目结构

```
pointtool/
  model.py      # 地址、信号类型、点模型；地址重叠折算到位
  reader.py     # CSV / XLSX 读取，表头定位，列名别名，量程与单位兜底
  rules.py      # 12 条校验规则、统计、地址占用矩阵
  generator.py  # SCL（UDT/DB/映射 FC）、接线 CSV、报告 Markdown
  cli.py        # check / gen / points
tests/          # 103 条用例，含真实 xlsx 结构、地址重叠边界
examples/       # 32 点正常表 + 12 点故意写错的表
docs/           # 设计说明、真实输出
```

## 测试

```console
$ python -m unittest discover -s tests -q
Ran 103 tests in 0.226s
OK
```

用例覆盖：地址解析与越界、BOOL/INT/REAL 的重叠边界、表头在第 3 行的表、GBK 编码的 CSV、
列名别名、备注里捞量程、12 条规则各自的正反例、SCL 的类型与初值、CLI 的退出码与生成物。

## 设计取舍

- **不用 openpyxl / pandas**：现场电脑装不了包，也没有外网。读 xlsx 只需要 `zipfile` + `xml.etree`，
  真正用到的特性只有"单元格是字符串还是数字"这一条。为这一个功能引入几 MB 依赖不划算。
- **发 SCL 文本，不发 `.ap17` 工程**：文本能进 Git、能 diff、能评审；工程文件是二进制，出了事没人看得懂。
- **报 Excel 行号，不报"第几个点"**：改表的人手上是 Excel，不是 Python 列表。
- **优化访问的 DB**：按符号寻址，加一个点不会把已有地址整体挪位——这是现场最怕的事。
- **`E` 挡生成、`W` 不挡**：工地上的表永远填不满，全都挡住等于没人用。

## 已知限制

- 只支持 S7-1200/1500 的 `I` / `Q` / `M` 区；DB 区（优化访问后本来也不该用绝对地址）未支持。
- 不做 EPLAN 图、不做端子排编号——那是画图软件的活，强行做只会两头不讨好。
- 地址重叠只在本文件内判断；跨表（比如另一个分区的点表）不检查。
- `xlsx` 的合并单元格只保留左上角的值，够用但不完美。
- 模拟量换算按线性；热电偶、流量开方这类非线性换算要自己在程序里补。

## 路线图

- [ ] `--template` 导出博途变量表格式（直接导入 PLC 变量，跳过 SCL）
- [ ] 跨表合并校验（多个分区点表一起查重叠）
- [ ] 生成 HMI 画面变量（WinCC Unified 标签）
- [ ] 中文位号 → 拼音缩写建议（`启动按钮SB1` → `SB1_Start`）

## 许可

MIT，见 [LICENSE](LICENSE)。
