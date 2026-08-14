"""串联买卖实验菜单：勾选弹种 + 买入→卖出间隔，写入 _chain_args.txt。"""
import tkinter as tk
from tkinter import messagebox, ttk

import config


ITEMS = list(config.BULLETS.keys())


def main():
    root = tk.Tk()
    root.title("df_trader - CHAIN BUY→SELL（实验，真实成交）")
    root.geometry("500x640")
    root.resizable(False, False)

    tk.Label(root, text="弹种（可多选，每组买 200 发后按最低价卖出）",
             font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", padx=12, pady=(12, 4))
    bullet_vars = {}
    for i, name in enumerate(ITEMS, 1):
        bullet_vars[i] = tk.IntVar()
        tk.Checkbutton(root, text=f"{i}. {name}", variable=bullet_vars[i],
                       anchor="w").pack(fill="x", padx=20)

    def set_all(val):
        for v in bullet_vars.values():
            v.set(val)

    sel_btns = tk.Frame(root)
    sel_btns.pack(pady=(2, 0))
    ttk.Button(sel_btns, text="全选", command=lambda: set_all(1)).pack(side="left", padx=8)
    ttk.Button(sel_btns, text="清空", command=lambda: set_all(0)).pack(side="left", padx=8)

    tk.Label(root, text="买入→卖出间隔（秒）", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", padx=12, pady=(14, 2))
    interval_var = tk.StringVar(value="30")
    tk.Entry(root, textvariable=interval_var, width=12).pack(anchor="w", padx=20)
    tk.Label(root, text="提示：真实买入并上架卖出，请保持游戏在前台、鼠标远离屏幕角落。",
             fg="gray", font=("Microsoft YaHei", 9)).pack(anchor="w", padx=12, pady=(10, 0))

    def start():
        selected = [i for i, v in bullet_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("提示", "请至少勾选一个弹种")
            return
        try:
            interval = int(interval_var.get())
            if interval < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "间隔必须是 0 或正整数秒")
            return
        with open("_chain_args.txt", "w", encoding="ascii") as f:
            f.write(",".join(str(i) for i in selected) + "\n")
            f.write(f"{interval}\n")
        root.destroy()

    def cancel():
        root.destroy()
        raise SystemExit(1)

    btns = tk.Frame(root)
    btns.pack(pady=18)
    ttk.Button(btns, text="开始（Start）", command=start).pack(side="left", padx=12)
    ttk.Button(btns, text="取消（Cancel）", command=cancel).pack(side="left", padx=12)

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
