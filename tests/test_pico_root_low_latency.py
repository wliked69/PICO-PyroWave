"""Replay the embedded helper with synthetic files, fake TIDs and stubbed Toybox."""

import re
import subprocess
from pathlib import Path

from tools.local.fast_build import git_shell

PATCH = Path(__file__).resolve().parents[1] / "patches/pico-root-low-latency-alvr.patch"
GPU = "sys/class/kgsl/kgsl-3d0"
CPU = "sys/devices/system/cpu/cpufreq"
NET = "proc/sys/net/core"
JOURNAL = "data/local/tmp/p4pw_root_orig.env"
STOCK = {
    f"{GPU}/thermal_pwrlevel": "6",
    f"{GPU}/devfreq/min_freq": "342000000",
    f"{GPU}/devfreq/max_freq": "726000000",
    "sys/class/devfreq/kgsl-busmon/min_freq": "160000000",
    f"{CPU}/policy0/scaling_min_freq": "384000",
    f"{CPU}/policy0/scaling_max_freq": "1900800",
    f"{CPU}/policy6/scaling_min_freq": "768000",
    f"{CPU}/policy6/scaling_max_freq": "1497600",
    f"{NET}/rmem_max": "16777216",
    f"{NET}/busy_read": "0",
    f"{NET}/busy_poll": "0",
    f"{NET}/netdev_budget": "300",
    f"{NET}/netdev_budget_usecs": "2000",
    "proc/irq/131/smp_affinity": "f0",
    "proc/irq/364/smp_affinity": "0c",
}
ON = "apply 3 1000000000 726000000 726000000 1 1 1 131 364\n"


def helper():
    diff = PATCH.read_text(encoding="utf8")
    section = diff.split("+++ b/alvr/client_core/src/pico_root_helper.sh\n", 1)[1].split("diff --git", 1)[0]
    return "".join(line[1:] for line in section.splitlines(keepends=True) if line.startswith("+"))


def test_root_patch_scope_and_write_whitelist():
    text = PATCH.read_text(encoding="utf8")
    paths = re.findall(r"^\+\+\+ b/(.+)$", text, re.M)
    assert paths and all(p.startswith("alvr/") and p.endswith((".rs", ".sh")) for p in paths)
    assert "PICO Root 极限低延迟模式（需 Root）" in text
    schema = text.split("+++ b/alvr/session/src/settings.rs", 1)[1].split("pub pico_root_low_latency: bool,", 1)[0]
    schema = schema.rsplit("#[serde(default)]", 1)[1]
    assert 'flag = "real-time"' in schema and "steamvr-restart" not in schema
    for forbidden in ("bus_split", "ifpc", "force_clk_on", "force_bus_on", "force_rail_on",
                      "force_no_nap", "min_pwrlevel", "max_pwrlevel", "scaling_governor",
                      "thermal-engine", "ThermalManagerService"):
        assert forbidden not in text
    sh = helper()
    assert sh.count("/sys/class/thermal/") == 2
    assert all("read -r" in line for line in sh.splitlines() if "/sys/class/thermal/" in line)
    assert "eval " not in sh and 'source "$journal"' not in sh and '. "$journal"' not in sh


def run_helper(root, commands, *, leftover="", observe="", extra=""):
    def put(name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n", encoding="ascii", newline="\n")

    for name, value in STOCK.items():
        put(name, value)
    for tid, name in enumerate(("android_main", "p4pw-openxr", "pyrowave_decode", "pws2-udp-rx", "other"), 51):
        put(f"proc/50/task/{tid}/comm", name)
    for tid, priority, allowed in [(52, 20, "6-7"), (53, 16, "7"), (54, 18, "6")]:
        put(f"proc/50/task/{tid}/stat", "0 " * 39 + f"{priority} 1")
        put(f"proc/50/task/{tid}/status", f"Cpus_allowed_list:\t{allowed}")
    put("proc/interrupts", "  131: 0 2 pci0_wlan_ce_7\n  364: 1 0 pci0_wlan_grp_dp_0\n  401: 0 pci0_wlan_ce_70")
    put(f"{GPU}/gpu_available_frequencies", "1200000000 1100000000 1050000000 1000000000")
    put("sys/class/thermal/thermal_zone36/temp", "53000")
    put("sys/class/thermal/thermal_zone134/temp", "38000")
    put("dev/cpu_dma_latency", "")
    (root / JOURNAL).parent.mkdir(parents=True, exist_ok=True)
    if leftover:
        put(JOURNAL, leftover)
        put(f"{GPU}/thermal_pwrlevel", "3")
        put("proc/irq/131/smp_affinity", "03")

    # No su, real procfs, sysfs, root filesystem, or scheduling syscalls.
    script = helper().replace("PATH=/system/bin", "PATH=/usr/bin:/bin")
    script = re.sub(r"(?<![\w.])/(data/local|sys|proc|dev/cpu_dma_latency)\b", r"./\1", script)
    script = script.replace("exec 9<\"$lock\"", ":").replace("-c ./dev/cpu_dma_latency", "-f ./dev/cpu_dma_latency")
    script = script.replace('if [ "$partial" = 0 ]', observe + '\n            if [ "$partial" = 0 ]')
    stubs = """
id() { echo 0; }
stat() { if [ "$2" = %u:%a ]; then echo 0:700; else echo 0:600:1; fi; }
toybox() { echo "$*" >> calls; }
"""
    (root / "test.sh").write_text(stubs + extra + "\n" + script, encoding="utf8", newline="\n")
    result = subprocess.run([git_shell("bash"), "--noprofile", "--norc", "test.sh"], cwd=root,
                            input=("50 52\nsample\n" + commands).encode(), capture_output=True, timeout=15)
    result.stdout = result.stdout.decode()
    result.stderr = result.stderr.decode()
    return result


def assert_restored(root):
    assert not (root / JOURNAL).exists()
    for name, expected in STOCK.items():
        assert (root / name).read_text().strip() == expected, name


def test_worker_reuses_crash_journal_repairs_drift_and_releases_each_group(tmp_path):
    observation = """
    echo "state $(cat "$gpu/thermal_pwrlevel") $(cat "$cpu/policy6/scaling_max_freq") $(cat "$net/rmem_max") $dma"
    if [ -f "$journal" ]; then
        cat "$journal" >> snapshots
        echo 6 > "$gpu/thermal_pwrlevel"
        echo 1497600 > "$cpu/policy6/scaling_max_freq"
    fi
"""
    result = run_helper(tmp_path, ON * 2 + "apply 0 0 0 0 0 0 0\n",
                        leftover="gpu_level=6\nirq_131=f0", observe=observation)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("state 3 3398400 67108864 1") == 2, result.stdout
    assert "state 6 1497600 16777216 0" in result.stdout
    assert "401:" not in result.stdout
    assert "RESTORED" in result.stdout
    assert_restored(tmp_path)
    snapshots = (tmp_path / "snapshots").read_text().splitlines()
    assert snapshots.count("gpu_level=6") == snapshots.count("irq_131=f0") == 2
    assert len(snapshots) == len(STOCK) * 2
    assert (tmp_path / "dev/cpu_dma_latency").read_bytes() == bytes(4)
    calls = (tmp_path / "calls").read_text().splitlines()
    for tid, mask, prio in [(52, "c0", 20), (53, "80", 16), (54, "40", 18)]:
        assert calls.count(f"taskset -p {mask} {tid}") == 1
        assert calls.count(f"chrt -R -f -p {tid} {prio}") == 1
        assert f"chrt -o -p {tid} 0" in calls
        assert f"taskset -p ff {tid}" in calls
    assert not any(" 51" in line or " 55" in line for line in calls)


def test_eof_restores_active_profile_and_rejects_foreign_irq(tmp_path):
    result = run_helper(tmp_path, ON)
    assert result.stdout.endswith("RESTORED\n"), result
    assert_restored(tmp_path)
    rejected = run_helper(tmp_path, ON, leftover="irq_401=ff")
    assert rejected.returncode != 0 and not rejected.stdout
    assert (tmp_path / JOURNAL).read_text() == "irq_401=ff\n"


def test_failed_restore_keeps_journal_and_never_reports_success(tmp_path):
    result = run_helper(tmp_path, ON, observe='mv "$gpu/devfreq" "$gpu/unavailable"')
    assert result.stdout.endswith("RETAINED\n"), result
    assert "gpu_min=342000000" in (tmp_path / JOURNAL).read_text()


def test_no_writes_if_a_snapshot_cannot_be_published(tmp_path):
    result = run_helper(tmp_path, ON, extra="mktemp() { return 1; }")
    assert "OK" not in result.stdout
    assert_restored(tmp_path)
    assert (tmp_path / "calls").read_text().splitlines() == ["flock -n 9"]
    assert (tmp_path / "dev/cpu_dma_latency").read_bytes() == b"\n"


def test_guardian_picks_up_new_threads_and_repairs_affinity_drift(tmp_path):
    observation = """
    mkdir -p proc/50/task/56
    echo pyrowave_decode > proc/50/task/56/comm
    echo 'Cpus_allowed_list: 0-7' > proc/50/task/54/status
"""
    result = run_helper(tmp_path, ON * 2, observe=observation)
    assert result.stdout.endswith("RESTORED\n"), result
    calls = (tmp_path / "calls").read_text().splitlines()
    assert calls.count("taskset -p 40 54") == 2
    assert calls.count("chrt -R -f -p 56 16") == 1
    assert "chrt -o -p 56 0" in calls
    assert_restored(tmp_path)
