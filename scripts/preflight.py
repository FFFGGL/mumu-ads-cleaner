#!/usr/bin/env python3
"""MuMu 去广告 —— 兼容性预检（只读，不改任何东西）。

换一台电脑 / 换一个 MuMu 版本想复现本方案前，先跑这个脚本：
它会核对本方案依赖的所有"硬编码锚点"是否仍然成立，并给出能不能直接复现的结论。

用法:
    python preflight.py                                   # 自动探测安装目录
    python preflight.py --install-dir "D:\\Program Files\\Netease\\MuMu"
    python preflight.py --install-dir ... --vmindex 0     # 同时检查运行中的模拟器内部状态

退出码: 0 = 可以直接复现；1 = 有差异需要人工确认；2 = 环境不满足（找不到模拟器/adb）
"""
import argparse
import os
import re
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 本方案依赖的锚点（版本会变，全部需要现场核对）
ANCHOR_PKGS = ["app.lawnchair", "com.mumu.store"]
ANCHOR_COMPONENTS = [
    "com.mumu.store/.widget.appWidgetProvider.AdBannerWidgetProvider",
    "com.mumu.store/.widget.appWidgetProvider.DailyDiscoveryWidgetProvider",
    "com.mumu.store/.widget.appWidgetProvider.HotActivityWidgetProvider",
    "com.mumu.store/.widget.appWidgetProvider.FlashSaleWidgetProvider",
    "com.mumu.store/.widget.receiver.WidgetOperateReceiver",
]
CANDIDATE_DIRS = [
    r"D:\Program Files\Netease\MuMu",
    r"C:\Program Files\Netease\MuMu",
    r"D:\Program Files\Netease\MuMuPlayer",
    r"C:\Program Files\Netease\MuMuPlayer",
    r"E:\Program Files\Netease\MuMu",
    r"F:\Program Files\Netease\MuMu",
]

issues = []
oks = []


def ok(msg):
    oks.append(msg)
    print(f"  [OK] {msg}")


def warn(msg):
    issues.append(msg)
    print(f"  [!!] {msg}")


def info(msg):
    print(f"  [--] {msg}")


def run(cmd, timeout=30):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def find_install_dir(explicit=None):
    for d in ([explicit] if explicit else []) + CANDIDATE_DIRS:
        if d and os.path.isdir(os.path.join(d, "nx_main")):
            return d
    return None


def main():
    ap = argparse.ArgumentParser(description="MuMu 去广告兼容性预检（只读）")
    ap.add_argument("--install-dir")
    ap.add_argument("--vmindex", type=int, default=0)
    ap.add_argument("--skip-device", action="store_true", help="只查 Windows 端，不连模拟器")
    args = ap.parse_args()

    print("=" * 62)
    print(" MuMu 去广告 · 兼容性预检（只读）")
    print("=" * 62)

    # ---------- 1. Windows 端 ----------
    print("\n[1] Windows 端")
    install = find_install_dir(args.install_dir)
    if not install:
        print("  [X] 未找到 MuMu 安装目录")
        print("      用 --install-dir 指定，例如 --install-dir \"D:\\Program Files\\Netease\\MuMu\"")
        return 2
    ok(f"安装目录 {install}")

    adb = os.path.join(install, "nx_main", "adb.exe")
    cli = os.path.join(install, "nx_main", "mumu-cli.exe")
    ok("adb.exe 存在") if os.path.isfile(adb) else warn("缺少 nx_main\\adb.exe")
    if os.path.isfile(cli):
        ok("mumu-cli.exe 存在（推荐通道，自带 root、免端口）")
        r = run([cli, "version"])
        m = re.search(r"[\d]+\.[\d]+\.[\d]+(?:\.[\d]+)?", r.stdout or "")
        if m:
            ok(f"MuMu 版本 {m.group(0)}")
    else:
        info("无 mumu-cli.exe，只能走 adb 通道（需自行开启 ADB 调试并 adb root）")

    nxdev = os.path.join(install, "nx_device")
    if os.path.isdir(nxdev):
        vers = sorted(
            (d for d in os.listdir(nxdev) if os.path.isdir(os.path.join(nxdev, d))),
            reverse=True,
        )
        ok(f"可用 Android 镜像: {', '.join(vers) or '未识别'}")
        if not any(v.startswith("15") or v.startswith("12") for v in vers):
            warn("镜像既非 12 也非 15，脚本里的 rcc 路径 / 组件名可能不适用")
    else:
        warn("缺少 nx_device 目录，无法确认 Android 镜像版本")

    startup = os.path.join(os.environ.get("APPDATA", ""), "Netease", "MuMuPlayer",
                           "data", "startupImage", "imageManager.json")
    if os.path.isfile(startup):
        ro = bool(os.stat(startup).st_mode & 0o200) is False
        ok(f"开屏广告索引存在（当前{'已只读' if ro else '可写，未屏蔽'}）")
    else:
        info(f"开屏广告索引尚未生成（模拟器冷启动一次后才有）: {startup}")

    if args.skip_device:
        return summarize()

    # ---------- 2. 连接设备 ----------
    print("\n[2] 连接模拟器")
    dev = None
    if os.path.isfile(cli):
        r = run([cli, "adb", "-v", str(args.vmindex), "-c", "devices"], timeout=40)
        m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)\s+device", r.stdout or "")
        if m:
            dev = m.group(1)
            ok(f"设备 {dev}")
    if not dev:
        for port in (16384, 16416, 7555, 5555, 16448):
            addr = f"127.0.0.1:{port}"
            run([adb, "connect", addr], timeout=15)
            r = run([adb, "-s", addr, "shell", "getprop", "ro.build.version.sdk"], timeout=20)
            if (r.stdout or "").strip():
                dev = addr
                ok(f"设备 {addr}")
                break
    if not dev:
        warn("未连接到模拟器 —— 先启动模拟器（mumu-cli control launch -v 0）再来查内部状态")
        return summarize()

    def sh(cmd, timeout=30):
        if os.path.isfile(cli):
            r = run([cli, "sh", "-v", str(args.vmindex), "-c", cmd], timeout=timeout)
        else:
            r = run([adb, "-s", dev, "shell", cmd], timeout=timeout)
        return (r.stdout or "").strip()

    sdk = sh("getprop ro.build.version.sdk")
    rel = sh("getprop ro.build.version.release")
    ok(f"Android {rel} (SDK {sdk})")
    if sdk not in ("31", "32", "35"):
        warn(f"Android SDK {sdk} 非 12(31/32) 或 15(35)，桌面/商店行为可能不同")

    # ---------- 3. 内部锚点 ----------
    print("\n[3] 系统内部锚点（决定方案能不能直接套用）")
    # 注意：pm list packages 只接受一个 filter，逐个查才准（用 pm path 判断包是否真实存在）
    for p in ANCHOR_PKGS:
        if "package:" in sh(f"pm path {p}"):
            ok(f"包存在 {p}")
        else:
            warn(f"包缺失 {p} —— 该版本桌面/广告来源可能改名，需要重新定位")

    dump = sh("dumpsys package com.mumu.store", timeout=60)
    missing = [c.split("/")[-1] for c in ANCHOR_COMPONENTS if c.split("/")[-1] not in dump]
    if missing:
        warn(f"广告组件缺失: {', '.join(missing)}（版本差异，需重新核对组件名）")
    else:
        ok("5 个广告组件全部存在，可直接 pm disable")

        # 进一步区分"存在但未禁用"和"已禁用"
        disabled_block = re.search(r"disabledComponents:(.*?)(?:\n\s*\n|\n\s*\w+:)", dump, re.S)
        block = disabled_block.group(1) if disabled_block else ""
        still_on = [c.split("/")[-1] for c in ANCHOR_COMPONENTS if c.split("/")[-1] not in block]
        if not still_on:
            ok("5 个广告组件均处于已禁用状态（去广告生效中）")
        else:
            info(f"组件存在但未禁用: {', '.join(still_on)} —— 需要执行清理")
        pkg_enabled = re.search(r"User 0:.*?enabled=(\d+)", dump, re.S)
        if pkg_enabled:
            info(f"com.mumu.store 主包 enabled={pkg_enabled.group(1)}（0=启用；3=disabled-user）")

    uid = sh("id -u")
    if uid == "0":
        ok("shell 具备 root（可持续化 / 改数据库）")
    else:
        warn(f"shell uid={uid}，非 root —— 组件禁用与数据库清理会失败，需先 adb root 或开启 ROOT")

    adb_root_avail = "restarting adbd as root" in (run([adb, "-s", dev, "root"], timeout=25).stdout or "")
    if adb_root_avail or uid == "0":
        ok("adb root 可用")
    else:
        info("adb root 未生效（MuMu 一般支持；若不行需在设置里开 ROOT）")

    dbs = sh("ls /data/user/0/app.lawnchair/databases/ 2>/dev/null")
    names = re.findall(r"launcher[\w.]*\.db", dbs)
    if names:
        ok(f"桌面数据库: {', '.join(sorted(set(names)))}（脚本用 launcher*.db 通配，容忍改名）")
    else:
        warn("未找到 launcher*.db —— 桌面可能未初始化或包名不同")

    ksud = sh("ls /data/adb 2>/dev/null")
    if "ksud" in ksud:
        ok("KernelSU 内核态就绪（/data/adb/ksud），可命令行装模块持久化")
    else:
        warn("无 /data/adb/ksud —— 只能做一次性清理；持久化需自行装 Magisk/KernelSU 模块")

    prop = sh("getprop nemud.player_engine")
    info(f"nemud.player_engine = '{prop}'（WOAPRO 表示搜索推广栏已关闭）")

    return summarize()


def summarize():
    print("\n" + "=" * 62)
    if not issues:
        print(" 结论：环境与本方案完全匹配，可直接复现。")
        print(" 下一步：python clean_mumu.py --install-dir <目录> --block-startup-ad")
        print("=" * 62)
        return 0
    print(f" 结论：{len(issues)} 项差异，需要人工确认后再动手。")
    for i, msg in enumerate(issues, 1):
        print(f"   {i}. {msg}")
    print("=" * 62)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
