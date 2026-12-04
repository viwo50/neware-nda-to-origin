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

from neware_to_origin import prepare_file, worksheet_data, worksheet_name, write_origin_project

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


def convert_folder(folder, files, events):
    output_folder = folder / "Origin_GCD"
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

    titles = list(worksheet_titles([sample for _, sample, _, _ in parsed]))
    names = worksheet_titles([worksheet_name(title) for title in titles], limit=True)
    worksheets = []
    for (source, sample, channel, columns), title, name in zip(parsed, titles, names):
        worksheets.append(worksheet_data(title, name, columns, sample, channel))
        events.put(("file", (len(files), f"{source.name} → {name}")))

    events.put(("working", f"正在保存 Origin 项目　{len(worksheets)} 张工作表"))
    try:
        output_folder.mkdir(exist_ok=True)
        stem = f"{folder.name or 'NDA'}_GCD"
        project = output_folder / f"{stem}.opju"
        suffix = 2
        while project.exists():
            project = output_folder / f"{stem}_{suffix}.opju"
            suffix += 1
        write_origin_project(project, worksheets)
    except (OSError, ValueError) as error:
        events.put(("error", str(error)))
        return
    events.put(("done", (project, f"完成　{len(worksheets)} 张工作表　失败 {failed}")))


def main():
    root = tk.Tk()
    root.title("NDA 批量转换到 Origin")
    root.geometry("700x410")
    root.minsize(540, 310)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)

    frame = ttk.Frame(root, padding=18)
    frame.grid(sticky="nsew")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(4, weight=1)
    ttk.Label(frame, text="选择 NDA 文件夹。每份文件保存为同一个 Origin 工作簿中的一张表。").grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
    )
    status = tk.StringVar(value="等待选择文件夹")
    ttk.Label(frame, textvariable=status, wraplength=495).grid(
        row=2, column=0, columnspan=2, sticky="w", pady=(12, 4)
    )
    progress = ttk.Progressbar(frame)
    progress.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 8))
    log = tk.Text(frame, height=8, wrap="word", state="disabled")
    log.grid(row=4, column=0, columnspan=2, sticky="nsew")
    scrollbar = ttk.Scrollbar(frame, orient="vertical", command=log.yview)
    scrollbar.grid(row=4, column=2, sticky="ns")
    log.configure(yscrollcommand=scrollbar.set)

    events = Queue()
    last_folder = None
    output_project = None
    running = False

    def poll_events():
        nonlocal output_project, running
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
                if event == "done":
                    output_project, summary = value
                    status.set(summary)
                    if output_project is not None:
                        open_button.state(["!disabled"])
                else:
                    status.set("项目保存失败")
                    messagebox.showerror("无法保存项目", value, parent=root)
        if running:
            root.after(100, poll_events)

    def select_folder():
        nonlocal last_folder, running
        choice = filedialog.askdirectory(parent=root, title="选择 NDA 文件夹", initialdir=last_folder)
        if not choice:
            return
        folder = last_folder = Path(choice)
        try:
            files = sorted(path for path in folder.iterdir() if path.suffix.lower() == ".nda" and path.is_file())
        except OSError as error:
            messagebox.showerror("无法读取文件夹", str(error), parent=root)
            return
        if not files:
            messagebox.showinfo("未找到 NDA", "所选文件夹中没有 NDA 文件。", parent=root)
            return
        running = True
        select_button.state(["disabled"])
        open_button.state(["disabled"])
        progress.configure(maximum=len(files), value=0)
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        Thread(target=convert_folder, args=(folder, files, events)).start()
        root.after(100, poll_events)

    def open_output():
        try:
            os.startfile(output_project)
        except OSError as error:
            messagebox.showerror("无法打开 Origin 项目", str(error), parent=root)

    def close_window():
        if running:
            messagebox.showinfo("正在转换", "请等本批文件处理完成后再关闭窗口。", parent=root)
        else:
            root.destroy()

    select_button = ttk.Button(frame, text="选择 NDA 文件夹并转换", command=select_folder)
    select_button.grid(row=1, column=0, sticky="w")
    open_button = ttk.Button(frame, text="打开 Origin 项目", command=open_output, state="disabled")
    open_button.grid(row=1, column=1, sticky="e", padx=(8, 0))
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
        main()
