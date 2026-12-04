"""新威 NDA v8 → Origin 工作表。运行 python neware_to_origin.py --help 查看参数。"""

import argparse
import base64
from collections import defaultdict
import csv
from itertools import groupby, zip_longest
import json
import math
import mmap
from pathlib import Path
import struct
import subprocess
import sys


PROGRAM_DIR = Path(__file__).resolve().parent

# 59 字节记录包含工步时间（s）、电压（0.1 mV）和按设备分辨率编码的容量。
RECORD = struct.Struct("<BIIBBii12xq20x")
ACTIVATION_CYCLES = (1, 3, 5)
ACTIVATION_STEPS = (3, 5)
CYCLING_STEPS = (8, 9, 11)
SPECIFIC_CAPACITY_UNIT = "mAh g⁻¹"
COLUMNS = (
    ("Cycle number", "", "X", "Cycling"),
    ("Specific capacity", SPECIFIC_CAPACITY_UNIT, "Y", ""),
    ("Specific capacity", SPECIFIC_CAPACITY_UNIT, "Y", ""),
    ("Coulombic efficiency", "%", "Y", ""),
    ("Capacity retention", "%", "Y", ""),
    ("Specific capacity", SPECIFIC_CAPACITY_UNIT, "X", "1st"),
    ("Voltage", "V", "Y", "1st"),
    ("Specific capacity", SPECIFIC_CAPACITY_UNIT, "X", "3rd"),
    ("Voltage", "V", "Y", "3rd"),
    ("Specific capacity", SPECIFIC_CAPACITY_UNIT, "X", "5th"),
    ("Voltage", "V", "Y", "5th"),
)


def read_nda(path, mass_override, activation_steps, cycling_steps, sample_override):
    """按设备分辨率解码容量，并按实测顺序统计完整循环。"""
    totals = defaultdict(dict)
    cycling_totals = defaultdict(dict)
    curves = defaultdict(list)
    expected_status = dict(zip(activation_steps + cycling_steps, (1, 2, 1, 3, 2)))

    with path.open("rb") as source:
        header = source.read(15)
        if len(header) != 15 or header[:6] != b"NEWARE":
            raise ValueError("文件缺少 Neware NDA 文件头。")
        if header[14] != 8:
            raise ValueError("该程序支持本样品对应的 Neware NDA v8 格式。")
        with mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
            if len(data) < 148:
                raise ValueError("NDA 文件头不完整。")
            device_start, device_size = struct.unpack_from("<II", data, 16)
            program_start, program_size = struct.unpack_from("<II", data, 48)
            info_start, info_size = struct.unpack_from("<II", data, 24)
            data_start, = struct.unpack_from("<I", data, 64)
            if not (
                148 <= program_start < data_start < len(data)
                and 148 <= device_start and 30 <= device_size
                and device_start + device_size <= program_start
                and program_start + program_size == data_start
                and program_size % 22 == 0
                and (len(data) - data_start) % RECORD.size == 0
            ):
                raise ValueError("NDA 的工步表或测量记录布局与本程序支持的 v8 格式不符。")
            program = {data[p]: data[p + 1] for p in range(program_start, data_start, 22)}
            if any(program.get(step) != status for step, status in expected_status.items()):
                raise ValueError("工步编号与文件的充放电类型不符，请检查 --activation-steps 和 --cycling-steps。")

            sample_name = sample_override
            channel = ""
            has_run_info = 148 <= info_start < info_start + 2 < info_start + info_size <= program_start
            if has_run_info:
                # 测试信息区前 3 字节依次是设备号、单元号和通道号。
                unit, channel_number = data[info_start + 1:info_start + 3]
                if unit and channel_number:
                    channel = f"{unit}-{channel_number}"
            if sample_name is None and has_run_info and info_size > 91:
                # v8 测试信息区的批号是以 NUL 结尾的文本，位于操作员字段之后。
                batch_end = data.find(b"\0", info_start + 91, info_start + info_size)
                if batch_end != -1:
                    batch = data[info_start + 91:batch_end].strip()
                    try:
                        sample_name = batch.decode("utf-8")
                    except UnicodeDecodeError:
                        sample_name = batch.decode("gb18030", errors="replace")
            if not sample_name or not sample_name.isprintable() or "\ufffd" in sample_name:
                raise ValueError("无法读取 NDA 批号，请用 --sample-name 指定放电列注释。")

            stored_mass, = struct.unpack_from("<f", data, 144)
            mass_mg = mass_override if mass_override is not None else float(f"{stored_mass:.7g}")
            if not math.isfinite(mass_mg) or mass_mg <= 0:
                raise ValueError("需要有效的活性物质质量，请用 --mass-mg 指定（mg）。")
            # 设备参数中的电流分辨率单位为 0.1 µA，容量累加器以该电流单位乘秒记录。
            resolution, = struct.unpack_from("<I", data, device_start + 26)
            if not resolution:
                raise ValueError("NDA 电流分辨率无效，无法换算容量。")
            capacity_scale = 36000 * mass_mg / resolution

            with memoryview(data)[data_start:] as records:
                previous_index = 0
                last_measurement = None
                previous_cycling_id = None
                cycling_number = 0
                for marker, index, cycle, step, status, time, voltage, capacity in RECORD.iter_unpack(records):
                    if marker == 255:  # 启动、暂停等事件记录
                        continue
                    if marker != 0 or index != previous_index + 1:
                        raise ValueError(f"NDA 测量记录编号异常：{index}。")
                    previous_index = index
                    if step not in expected_status:
                        last_measurement = None
                        continue
                    if cycle < 1 or status != expected_status[step] or capacity < 0:
                        raise ValueError(f"第 {cycle} 圈的工步 {step} 有无效记录。")
                    if step in cycling_steps:
                        # 与 BTSDA 一致，原始圈号重用时仍按实测顺序统计。
                        if cycle != previous_cycling_id:
                            cycling_number += 1
                        previous_cycling_id = cycle
                        cycle = cycling_number
                    stage = cycling_totals if step in cycling_steps else totals
                    last_measurement = cycle, step, voltage
                    previous = stage[cycle].get(step)
                    if previous is not None and (time < previous[0] or capacity < previous[1]):
                        raise ValueError(f"第 {cycle} 圈的工步 {step} 容量或时间回退，请核对原始记录。")
                    stage[cycle][step] = time, capacity
                    if step in activation_steps and cycle in ACTIVATION_CYCLES:
                        curves[cycle, step].append((capacity / capacity_scale, voltage / 10000))

            # 文件若在最后一个放电工步中截断，用工步表中的截止电压判断该圈是否结束。
            if last_measurement is not None:
                cycle, step, voltage = last_measurement
                if step == cycling_steps[-1]:
                    step_start = next(p for p in range(program_start, data_start, 22) if data[p] == step)
                    cutoff, = struct.unpack_from("<i", data, step_start + 10)
                    if cutoff > 0 and voltage > cutoff:
                        del cycling_totals[cycle][step]
    for cycle, steps in cycling_totals.items():
        totals[cycle].update(steps)
    return mass_mg, sample_name, channel, totals, curves, capacity_scale


def assemble_columns(totals, curves, capacity_scale, activation_steps, cycling_steps):
    """生成 A–K 各列。曲线间的空行用于断开两条分支。"""
    activation = sorted(cycle for cycle, steps in totals.items() if any(s in steps for s in activation_steps))
    if activation != list(range(1, 6)) or any(
        totals[cycle].get(step, (0, 0))[1] <= 0 for cycle in activation for step in activation_steps
    ):
        raise ValueError("未找到完整的 5 圈活化记录。")

    cycle_rows = []
    incomplete = []
    cc, cv, discharge = cycling_steps
    for cycle, steps in sorted(totals.items()):
        if not any(step in steps for step in cycling_steps):
            continue
        if any(steps.get(step, (0, 0))[1] <= 0 for step in (cc, discharge)) or cv not in steps:
            incomplete.append(cycle)
            continue
        charge_capacity = (steps[cc][1] + steps[cv][1]) / capacity_scale
        discharge_capacity = steps[discharge][1] / capacity_scale
        cycle_rows.append((cycle, charge_capacity, discharge_capacity))
    if not cycle_rows:
        raise ValueError("未找到同时包含完整充放电工步的循环。")
    columns = list(zip(*cycle_rows))
    columns.extend(((), ()))  # D、E 由 Origin 的 F(x) 公式填充。

    for cycle in ACTIVATION_CYCLES:
        charge_curve = curves[cycle, activation_steps[0]]
        discharge_curve = curves[cycle, activation_steps[1]]
        columns.extend(zip(*(charge_curve + [(None, None)] + discharge_curve)))
    return columns, incomplete


# 使用系统自带的 Windows PowerShell 调用独立 Origin COM 实例。
# JSON 通过标准输入传输，文件路径不会作为 PowerShell 代码执行。
ORIGIN_COM_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$data = [Console]::In.ReadToEnd() | ConvertFrom-Json
$origin = New-Object -ComObject Origin.Application
function Write-Worksheet($worksheet, $bookName, $number) {
    if (-not $origin.Execute("page.active=$number;", $bookName)) {
        throw "Unable to activate worksheet $number"
    }
    $sheet = $origin.FindWorksheet($bookName)
    $sheet.Cols = $worksheet.columns.Count
    $sheet.Rows = $worksheet.rows
    for ($i = 0; $i -lt $worksheet.columns.Count; $i++) {
        $spec = $worksheet.columns[$i]
        $col = $sheet.Columns.Item($i)
        $col.LongName = $spec.label
        $col.Units = $spec.unit
        $col.Comments = $spec.comment
        $columnType = if ($spec.axis -eq 'X') { 4 } else { 1 }
        $columnNumber = $i + 1
        if (-not $origin.Execute("wks.col$columnNumber.type=$columnType;", $bookName)) {
            throw "Unable to set the axis of column $columnNumber"
        }
        foreach ($section in $spec.sections) {
            if (-not $origin.PutWorksheet($bookName, [double[]]$section.values, $section.start, $i)) {
                throw "Unable to write column $columnNumber"
            }
        }
    }
    $formulaCommands = @(
        'wks.labels(LUCO);',
        'csetvalue col:=4 formula:="100*col(C)/col(B)" recalculate:=1;',
        'csetvalue col:=5 formula:="100*col(C)/col(C)[1]" recalculate:=1;'
    )
    foreach ($command in $formulaCommands) {
        if (-not $origin.Execute($command, $bookName)) {
            throw "Unable to execute Origin formula command: $command"
        }
    }
    $sheet.LongName = $worksheet.title
}
try {
    $bookName = $origin.CreatePage(2, 'GCD', 'Origin', 2)
    if (-not $origin.Execute("page.nlayers=$($data.worksheets.Count);", $bookName)) {
        throw 'Unable to create worksheets'
    }
    $sheets = @(
        for ($i = 0; $i -lt $data.worksheets.Count; $i++) {
            Write-Worksheet $data.worksheets[$i] $bookName ($i + 1)
            $origin.FindWorksheet($bookName)
        }
    )
    $desiredNames = @($data.worksheets | ForEach-Object { $_.name })
    for ($i = 0; $i -lt $sheets.Count; $i++) {
        $temporary = "NDAImport$($i + 1)"
        while ($desiredNames -contains $temporary) { $temporary += '_' }
        $sheets[$i].Name = $temporary
    }
    for ($i = 0; $i -lt $sheets.Count; $i++) {
        $sheets[$i].Name = $data.worksheets[$i].name
    }
    $null = $origin.Execute('page.active=1;', $bookName)
    if (-not $origin.Save($data.path)) {
        throw 'Origin could not save the project'
    }
} finally {
    $null = $origin.Exit()
}
"""


def worksheet_data(title, name, columns, sample_name, channel):
    comments = {1: channel, 2: sample_name}
    specs = []
    for index, ((label, unit, axis, comment), values) in enumerate(zip(COLUMNS, columns)):
        sections = []
        for present, group in groupby(enumerate(values), key=lambda pair: pair[1] is not None):
            if present:
                start, first_value = next(group)
                sections.append(dict(start=start, values=[first_value] + [value for _, value in group]))
        specs.append(dict(label=label, unit=unit, axis=axis,
                          comment=comments.get(index, comment), sections=sections))
    return dict(title=title, name=name, columns=specs, rows=max(map(len, columns)))


def worksheet_name(title):
    forbidden = r'{}`|"<>()[\]!'
    name = title.translate(str.maketrans({character: "_" for character in forbidden})).strip()
    if not name or not (name[0].isalnum() or name[0] in ".,@"):
        name = "NDA_" + name
    return name[:64 if name.isascii() else 21].rstrip()


def write_origin_project(path, worksheets):
    if sys.platform != "win32":
        raise ValueError("保存 Origin 项目需要安装了 Origin 的 Windows。")
    if not 1 <= len(worksheets) <= 1024 or path.suffix.lower() != ".opju" or path.exists():
        raise ValueError("请提供 1–1024 张工作表，并指定尚不存在的 .opju 文件。")
    command = base64.b64encode(ORIGIN_COM_SCRIPT.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
        input=json.dumps(dict(path=str(path), worksheets=worksheets)).encode("ascii"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode or not path.is_file():
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"Origin 项目保存失败。\n{detail}")


def write_csv(path, columns):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([f"{name} ({unit})" if unit else name for name, unit, _, _ in COLUMNS])
        writer.writerows(zip_longest(*columns))


def prepare_file(nda, *, mass_mg=None, sample_name=None,
                 activation_steps=ACTIVATION_STEPS, cycling_steps=CYCLING_STEPS):
    if len(set(activation_steps + cycling_steps)) != 5:
        raise ValueError("请为五个充放电工步指定不同的编号。")
    mass, sample, channel, totals, curves, capacity_scale = read_nda(
        nda, mass_mg, activation_steps, cycling_steps, sample_name
    )
    columns, incomplete = assemble_columns(totals, curves, capacity_scale, activation_steps, cycling_steps)
    return mass, sample, channel, columns, incomplete


def convert_file(nda, output, *, csv_output=False, **options):
    suffix = ".csv" if csv_output else ".opju"
    if output.suffix.lower() != suffix or output.exists():
        raise ValueError(f"请指定尚不存在、后缀为 {suffix} 的输出路径。")
    mass, sample, channel, columns, incomplete = prepare_file(nda, **options)
    if csv_output:
        write_csv(output, columns)
    else:
        write_origin_project(output, [worksheet_data(sample, worksheet_name(sample), columns, sample, channel)])
    return mass, sample, len(columns[0]), incomplete


def main():
    parser = argparse.ArgumentParser(description="将本实验工步的新威 NDA v8 转为 Origin A–K 工作表。")
    parser.add_argument("nda", type=Path, help="输入 NDA 文件")
    parser.add_argument("-o", "--output", type=Path, help="输出文件路径，默认保存在程序所在目录")
    parser.add_argument("--csv", action="store_true", help="输出可导入 Origin 的 CSV，无需安装 Origin")
    parser.add_argument("--mass-mg", type=float, help="覆盖 NDA 中记录的活性物质质量（mg）")
    parser.add_argument("--sample-name", help="覆盖 NDA 批号，用作 Origin 的放电比容量列注释")
    parser.add_argument("--activation-steps", type=int, nargs=2, default=ACTIVATION_STEPS,
                        metavar=("CHARGE", "DISCHARGE"), help="活化充电和放电工步，默认 3 5")
    parser.add_argument("--cycling-steps", type=int, nargs=3, default=CYCLING_STEPS,
                        metavar=("CC", "CV", "DISCHARGE"), help="循环恒流充电、恒压充电和放电工步，默认 8 9 11")
    args = parser.parse_args()
    suffix = ".csv" if args.csv else ".opju"
    path = (args.output or PROGRAM_DIR / (args.nda.stem + "_GCD" + suffix)).resolve()
    try:
        mass, sample_name, cycle_count, incomplete = convert_file(
            args.nda, path, mass_mg=args.mass_mg, sample_name=args.sample_name,
            activation_steps=tuple(args.activation_steps), cycling_steps=tuple(args.cycling_steps),
            csv_output=args.csv,
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"错误：{error}\n")
    print(f"样品 {sample_name}，活性质量 {mass:g} mg，导出 {cycle_count} 圈充放电及活化第 1、3、5 圈曲线。")
    if incomplete:
        print("充放电记录不全，已跳过循环：" + "、".join(map(str, incomplete)))
    print(path)


if __name__ == "__main__":
    main()
