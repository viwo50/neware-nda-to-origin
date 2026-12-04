"""批量将同工步的 NDA 文件转换为 Origin 项目。"""

import json
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from neware_to_origin import PROGRAM_DIR, prepare_file, worksheet_data, worksheet_name, write_csv, write_origin_project

READ_TIMEOUT_SECONDS = 30


def read_batch_file(source, timeout=READ_TIMEOUT_SECONDS):
    interpreter = Path(sys.executable)
    if interpreter.name.lower() == "pythonw.exe":
        interpreter = interpreter.with_name("python.exe")
    script = Path(__file__).resolve()
    try:
        result = subprocess.run(
            [str(interpreter), "-X", "utf8", str(script), "--read-file", str(source)],
            capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError(
            f"读取超过 {timeout:g} 秒，已跳过。若文件在 OneDrive，请先下载到本机。"
        ) from error
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(detail or f"读取进程异常退出（{result.returncode}）。")
    return json.loads(result.stdout)


def worksheet_titles(samples, limit=0):
    reserved = {sample.casefold() for sample in samples}
    used = set()
    for sample in samples:
        title = sample
        suffix = 2
        while title.casefold() in used or (title != sample and title.casefold() in reserved):
            ending = f"_{suffix}"
            name_limit = (64 if sample.isascii() else 21) if limit else 0
            stem = sample[:name_limit - len(ending)] if name_limit else sample
            title = stem + ending
            suffix += 1
        used.add(title.casefold())
        yield title


def convert_folder(folder, files, events, *, output_stem=None, csv_output=False):
    if csv_output and len(files) != 1:
        events.put(("error", "CSV 导出只支持单文件转换。"))
        return
    parsed = []
    failed = 0
    for number, source in enumerate(files, 1):
        events.put(("working", f"正在读取 {number}/{len(files)}　{source.name}（最多 {READ_TIMEOUT_SECONDS} 秒）"))
        try:
            mass, sample, channel, columns, incomplete = read_batch_file(source)
        except Exception as error:
            failed += 1
            result = f"失败　{error}"
        else:
            parsed.append((source, sample, channel, columns))
            result = f"已读取　{sample} · {mass:g} mg · {len(columns[0])} 圈"
            if incomplete:
                result += "（不完整循环：" + "、".join(map(str, incomplete)) + "）"
        events.put(("file", (number, f"{source.name}　{result}")))

    if not parsed:
        events.put(("done", (None, f"无可导出的数据　失败 {failed}")))
        return

    extension = ".csv" if csv_output else ".opju"
    try:
        stem = f"{output_stem or folder.name or 'NDA'}_GCD"
        output = PROGRAM_DIR / f"{stem}{extension}"
        suffix = 2
        while output.exists():
            output = PROGRAM_DIR / f"{stem}_{suffix}{extension}"
            suffix += 1
        if csv_output:
            events.put(("working", "正在保存 CSV 文件"))
            write_csv(output, parsed[0][3])
            summary = "完成　已保存 CSV"
        else:
            titles = list(worksheet_titles([sample for _, sample, _, _ in parsed]))
            names = worksheet_titles([worksheet_name(title) for title in titles], limit=True)
            worksheets = []
            for (source, sample, channel, columns), title, name in zip(parsed, titles, names):
                worksheets.append(worksheet_data(title, name, columns, sample, channel))
                events.put(("file", (len(files), f"{source.name} → {name}")))
            events.put(("working", f"正在保存 Origin 项目　{len(worksheets)} 张工作表"))
            write_origin_project(output, worksheets)
            summary = f"完成　{len(worksheets)} 张工作表　失败 {failed}"
    except (OSError, ValueError) as error:
        events.put(("error", str(error)))
        return
    events.put(("done", (output, summary)))


def find_nda_files(folder, recursive=False):
    entries = folder.rglob("*") if recursive else folder.iterdir()
    return sorted(path for path in entries if path.suffix.lower() == ".nda" and path.is_file())


def main(recursive=False, single=False):
    root = tk.Tk()
    root.title("NDA 单文件转换" if single else "NDA 批量转换到 Origin")
    root.geometry("700x410")
    root.minsize(540, 310)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)

    frame = ttk.Frame(root, padding=18)
    frame.grid(sticky="nsew")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(5, weight=1)
    scan_scope = "所选文件夹及其所有子文件夹" if recursive else "所选文件夹的顶层"
    instructions = (
        "选择一份 NDA，结果保存在程序所在目录。"
        if single else f"扫描{scan_scope}，将数据合并为一个 Origin 项目并保存到程序所在目录。"
    )
    ttk.Label(frame, text=instructions).grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
    )
    format_picker = None
    if single:
        format_row = ttk.Frame(frame)
        format_row.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(format_row, text="保存格式").pack(side="left", padx=(0, 8))
        format_picker = ttk.Combobox(
            format_row, values=("Origin 项目 (.opju)", "CSV 文件 (.csv)"), state="readonly", width=22
        )
        format_picker.current(0)
        format_picker.pack(side="left")
    status = tk.StringVar(value="等待选择文件" if single else "等待选择文件夹")
    ttk.Label(frame, textvariable=status, wraplength=495).grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(12, 4)
    )
    progress = ttk.Progressbar(frame)
    progress.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 8))
    log = tk.Text(frame, height=8, wrap="word", state="disabled")
    log.grid(row=5, column=0, columnspan=2, sticky="nsew")
    scrollbar = ttk.Scrollbar(frame, orient="vertical", command=log.yview)
    scrollbar.grid(row=5, column=2, sticky="ns")
    log.configure(yscrollcommand=scrollbar.set)

    events = Queue()
    last_folder = None
    output_file = None
    running = False

    def poll_events():
        nonlocal output_file, running
        while True:
            try:
                event, value = events.get_nowait()
            except Empty:
                break
            if event == "working":
                status.set(value)
            elif event == "file":
                number, line = value
                progress["value"] = number
                log.configure(state="normal")
                log.insert("end", line + "\n")
                log.see("end")
                log.configure(state="disabled")
            else:
                running = False
                select_button.state(["!disabled"])
                if format_picker is not None:
                    format_picker.state(["!disabled"])
                if event == "done":
                    output_file, summary = value
                    status.set(summary)
                    if output_file is not None:
                        open_button["text"] = "打开 CSV 文件" if output_file.suffix == ".csv" else "打开 Origin 项目"
                        open_button.state(["!disabled"])
                else:
                    status.set("保存失败")
                    messagebox.showerror("无法保存文件", value, parent=root)
        if running:
            root.after(100, poll_events)

    def select_input():
        nonlocal last_folder, running
        if single:
            choice = filedialog.askopenfilename(
                parent=root, title="选择 NDA 文件", initialdir=last_folder, filetypes=[("新威 NDA", "*.nda")]
            )
        else:
            choice = filedialog.askdirectory(parent=root, title="选择 NDA 文件夹", initialdir=last_folder)
        if not choice:
            return
        selected = Path(choice)
        if single:
            folder, files, output_stem = selected.parent, [selected], selected.stem
        else:
            folder, output_stem = selected, None
            try:
                files = find_nda_files(folder, recursive)
            except OSError as error:
                messagebox.showerror("无法读取文件夹", str(error), parent=root)
                return
        if not files:
            messagebox.showinfo("未找到 NDA", "所选文件夹中没有 NDA 文件。", parent=root)
            return
        last_folder = folder
        csv_output = format_picker is not None and format_picker.current() == 1
        running = True
        select_button.state(["disabled"])
        open_button.state(["disabled"])
        if format_picker is not None:
            format_picker.state(["disabled"])
        progress.configure(maximum=len(files), value=0)
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        Thread(
            target=convert_folder, args=(folder, files, events),
            kwargs={"output_stem": output_stem, "csv_output": csv_output},
        ).start()
        root.after(100, poll_events)

    def open_output():
        try:
            os.startfile(output_file)
        except OSError as error:
            messagebox.showerror("无法打开导出文件", str(error), parent=root)

    def close_window():
        if running:
            messagebox.showinfo("正在转换", "请等本批文件处理完成后再关闭窗口。", parent=root)
        else:
            root.destroy()

    select_text = "选择 NDA 文件并转换" if single else "选择 NDA 文件夹并转换"
    select_button = ttk.Button(frame, text=select_text, command=select_input)
    select_button.grid(row=2, column=0, sticky="w")
    open_button = ttk.Button(frame, text="打开导出文件" if single else "打开 Origin 项目",
                             command=open_output, state="disabled")
    open_button.grid(row=2, column=1, sticky="e", padx=(8, 0))
    root.protocol("WM_DELETE_WINDOW", close_window)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--read-file":
        source = Path(sys.argv[2])
        try:
            print(json.dumps(prepare_file(source)))
        except OSError as error:
            try:
                attributes = getattr(source.stat(), "st_file_attributes", 0)
            except OSError:
                attributes = 0
            # Windows 脱机文件和按需下载文件的属性。
            if attributes & (0x1000 | 0x40000 | 0x400000):
                sys.exit(f"云文件读取失败，请先将文件下载到本机后重试。原始错误：{error}")
            sys.exit(str(error))
        except ValueError as error:
            sys.exit(str(error))
    else:
        main(recursive=sys.argv[1:] == ["--recursive"], single=sys.argv[1:] == ["--single"])
