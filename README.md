# Neware NDA to Origin

将新威电池测试系统的 GCD 数据（`.nda`）转换为可直接绘图的 Origin 项目（`.opju`）。支持提取活化阶段的比容量–电压曲线，以及正式循环的充电比容量、放电比容量、库仑效率和容量保持率。单文件也可导出 CSV。**导入origin之后，通过模板使用origin批量绘图功能一键出图，方便绘图细节调整和保留原始数据。**

## 一键转换

1. 完整解压便携包 `Neware_NDA_to_Origin_Portable_Bold.zip`，将 `.cmd` 和 `.py` 文件放在同一目录。
2. 双击对应的启动文件。在窗口中选择 NDA 文件或文件夹。单文件模式可先选择保存格式。
3. 转换结束后，点击 **打开 Origin 项目** 或 **打开 CSV 文件**。结果也可在程序所在目录找到。

| 要转换的数据 | 双击运行 | 输出 |
| --- | --- | --- |
| 一份 NDA 文件 | `NDA单文件转换.cmd` | `原文件名_GCD.opju` 或 `原文件名_GCD.csv` |
| 文件夹顶层的 NDA 文件 | `NDA批量转换.cmd` | `文件夹名_GCD.opju` |
| 文件夹及所有层级子目录里的 NDA 文件 | `NDA批量转换含子目录.cmd` | `文件夹名_GCD.opju` |

批量转换生成**一个 Origin 项目、一个工作簿**。每份成功读取的 NDA 占一张工作表，按 NDA 批号命名。同一批号重复时，表名依次加 `_2`、`_3` 等后缀。输出文件重名时，图形界面也会自动加数字后缀。

### 运行环境

- Windows 和 Python 3。图形界面需要 Python 的 Tcl/Tk 组件，双击启动器需要系统能找到 `pythonw.exe` 或 `pyw.exe`。
- 导出 Origin 项目需要本机安装 Origin，已在 OriginPro 2024b 验证。导出 CSV 只需要 Python。
- Python 脚本使用标准库，无需运行 `pip install`。

## Origin 工作表

| 列 | Origin 长名称 | 单位 | 注释或计算方式 |
| --- | --- | --- | --- |
| A（X） | Cycle number | | 正式循环从 1 开始编号 |
| B（Y） | Specific capacity | mAh g⁻¹ | 充电比容量，注释为 NDA 的单元号和通道号，例如 `11-4` |
| C（Y） | Specific capacity | mAh g⁻¹ | 放电比容量，注释为 NDA 批号 |
| D（Y） | Coulombic efficiency | % | Origin 在 `F(x)` 中用 `100*col(C)/col(B)` 计算库仑效率 |
| E（Y） | Capacity retention | % | Origin 在 `F(x)` 中用 `100*col(C)/col(C)[1]` 计算放电容量保持率 |
| F/G、H/I 等 | Specific capacity（X） / Voltage（Y） | mAh g⁻¹ / V | 每圈活化占一组 X/Y 列，注释用 `1st`、`2nd` 等标明圈次 |

每组活化曲线的 `F(x)` 行在 X 列显示充电终点比容量，在 Y 列显示**放电终点比容量（加粗）**，均保留四位小数。充电、放电两段曲线之间留一个空行，便于在 Origin 中分开绘制。

CSV 可导入 Origin。D、E 列留空，库仑效率与容量保持率的公式以及活化终点的 `F(x)` 标注随 `.opju` 项目保存。

## 工步识别与容量换算

- **活化圈数**按 NDA 工步表和实测记录识别，支持 0–5 圈。实际活化 3 圈时，从原始测试的第 4 圈开始统计正式循环。超过 5 圈的活化工步记录归入正式循环。测试只有一组充放电工步时，默认按 0 圈活化处理。
- **正式循环**支持恒流充电后放电，也支持恒流充电、恒压充电后放电。同一圈执行了恒压充电时，充电容量取恒流和恒压两段的终点容量之和。统计按实测顺序排列，跳过缺少有效充电或放电记录的循环。
- **比容量**由 NDA 中的原始容量累加值按设备电流分辨率换算为 mAh，再除以活性物质质量（g）。不放心可与新威 BTSDA 导出值核对。

## 命令行转换

在程序目录打开 PowerShell。

```powershell
# 导出 Origin 项目，默认保存在程序目录
python -X utf8 .\neware_to_origin.py "D:\实验数据\样品.nda"

# 导出 CSV 并指定输出路径
python -X utf8 .\neware_to_origin.py "D:\实验数据\样品.nda" --csv -o "D:\实验数据\样品_GCD.csv"
```

| 参数 | 用途 |
| --- | --- |
| `--csv` | 导出 CSV。默认导出 Origin 项目。 |
| `-o PATH` | 指定输出路径，目标文件须尚不存在。 |
| `--mass-mg 2.205` | 指定活性物质质量，单位为 mg。 |
| `--sample-name 样品A` | 指定样品名，用于工作表名和放电列注释。 |
| `--activation-steps 3 5` | 指定活化的恒流充电和放电工步编号。 |
| `--cycling-steps 8 11` 或 `--cycling-steps 8 9 11` | 指定正式循环的工步编号，依次为恒流充电、可选的恒压充电、放电。 |

工步编号按实际测试设置填写。运行 `python -X utf8 .\neware_to_origin.py --help` 可查看完整参数。

## 常见问题

- **批量转换时某个文件失败**。程序会记录文件名和错误，继续处理下一份。单份读取超过 30 秒会被跳过。若文件位于 OneDrive，请先下载到本地。
- **提示容量或时间回退**。请在新威软件中检查提示圈次和工步的时间、容量与截止电压记录。
- **提示 NDA 布局不支持**。程序支持已验证的 Neware NDA v8 文件布局。请检查源文件的格式和完整性。

## 项目文件

| 文件 | 用途 |
| --- | --- |
| `neware_to_origin.py` | 读取 NDA、提取数据、保存 Origin 或 CSV，提供单文件命令行入口 |
| `neware_batch_gui.py` | 图形界面、批量读取和项目合并 |
| 三个 `.cmd` 文件 | 单文件、批量和含子目录的双击启动入口 |
