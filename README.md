# Neware NDA to Origin

将新威电池测试系统的 GCD 数据（`.nda`）整理成 Origin 项目（`.opju`），用于绘制活化曲线、循环比容量、库仑效率和容量保持率。批量转换时，每份 NDA 对应同一工作簿中的一张表，表名取自 NDA 批号。

## 运行环境

- Windows 和 Python 3。双击版需要 Python 的 Tcl/Tk 组件，且系统能找到 `pythonw.exe` 或 `pyw.exe`。
- 生成 `.opju` 需要本机安装 Origin。程序通过 Windows PowerShell 调用 Origin COM，已在 OriginPro 2024b 验证。
- 无需安装第三方 Python 包。单文件导出 CSV 时无需安装 Origin。

## 快速开始

### 批量转换

1. 下载并解压仓库源码，将 Python 脚本和 Windows 启动文件放在同一目录。
2. 双击 `NDA批量转换.cmd`，点击 **选择 NDA 文件夹并转换**。
3. 转换完成后点击 **打开 Origin 项目**。

双击版处理所选目录顶层的 `.nda` 文件，项目直接保存在程序所在目录。相同批号的工作表按文件顺序加 `_2`、`_3` 等后缀。再次导出会为项目文件名加后缀，已有文件可以继续使用。

### 批量转换含子目录的文件夹

双击 `NDA批量转换含子目录.cmd`，选择最外层的数据文件夹。程序会处理该文件夹及所有层级子文件夹里的 `.nda` 文件，合并为一个 Origin 项目，保存在程序所在目录。每份文件占一张表，重复批号自动加后缀。

### 单文件转换

双击 `NDA单文件转换.cmd`，在 **保存格式** 中选择 **Origin 项目 (.opju)** 或 **CSV 文件 (.csv)**，然后选择一份 NDA。结果直接保存在程序所在目录，文件名带有 `_GCD`。转换完毕后，可直接打开输出文件。

### 命令行单文件转换

在脚本所在目录打开 PowerShell。输入和输出路径包含空格时，保留双引号。

```powershell
python -X utf8 .\neware_to_origin.py "D:\实验数据\样品.nda" -o "D:\实验数据\样品_GCD.opju"
```

仅导出数据或未安装 Origin 时，可生成 CSV。

```powershell
python -X utf8 .\neware_to_origin.py "D:\实验数据\样品.nda" --csv -o "D:\实验数据\样品_GCD.csv"
```

| 可选参数 | 用途 |
| --- | --- |
| `-o PATH` | 指定新的输出文件路径。省略时保存到程序所在目录。 |
| `--mass-mg 2.205` | 手动指定活性物质质量，单位为 mg。 |
| `--sample-name 样品名` | 手动指定样品名，用于工作表名和放电列注释。 |
| `--activation-steps 3 5` | 指定活化充电、放电工步编号。 |
| `--cycling-steps 8 9 11` | 指定循环的恒流充电、恒压充电和放电工步编号。 |

## Origin 工作表格式

| 列 | 内容 | 单位或注释 |
| --- | --- | --- |
| A | 后续循环序号 | X 列 |
| B | 充电比容量 | mAh/g，注释为 NDA 记录的单元号和通道号，例如 `11-4` |
| C | 放电比容量 | mAh/g，注释为 NDA 批号 |
| D | 库仑效率 | %，Origin `F(x)` 公式为 `100*col(C)/col(B)` |
| E | 放电容量保持率 | %，Origin `F(x)` 公式为 `100*col(C)/col(C)[1]` |
| F/G、H/I、J/K | 活化第 1、3、5 圈的比容量（X）和电压（Y） | mAh/g 和 V |

后续循环的充电容量为恒流与恒压两步之和。程序按 NDA 中的设备分辨率和活性物质质量换算比容量。活化曲线的充电、放电分支各自从零容量开始绘制，两段数据之间留一个空行。CSV 中 D、E 列留空，`F(x)` 公式随 Origin 项目生成。

## 支持范围

- 支持已验证的 Neware NDA v8 文件布局。默认流程包含 5 圈活化，随后是恒流充电、恒压充电和放电循环。
- 后续循环按记录顺序编号，续测导致原始圈号重新开始时仍保留前后记录。统计表会跳过不完整的循环。
- 批量读取单份文件超过 30 秒时会跳过该文件并继续。位于 OneDrive 的文件可先下载到本机再转换。

## 仓库文件

| 文件 | 用途 |
| --- | --- |
| [neware_to_origin.py](neware_to_origin.py) | NDA 解析、数据提取和单文件转换 |
| [neware_batch_gui.py](neware_batch_gui.py) | 批量处理和图形界面 |
| [NDA批量转换.cmd](NDA批量转换.cmd) | Windows 双击入口 |
| [NDA批量转换含子目录.cmd](NDA批量转换含子目录.cmd) | 递归批量转换的 Windows 双击入口 |
| [NDA单文件转换.cmd](NDA单文件转换.cmd) | 单文件转换的 Windows 双击入口 |
