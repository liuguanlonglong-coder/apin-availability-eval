"""余额/限流看门狗：低余额、429、零响应时打印告警并强制停止对应 runner。"""
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env.local"

RUNS = {
    "A3": {
        "run_id": "p5_census_flash_nothink_rep2",
        "logs": ["p5/p5_census_flash_nothink_rep2_resume.log", "p5/p5_census_flash_nothink_rep2.log"],
        "vendor": "deepseek",
    },
    "A1": {
        "run_id": "p5_census_glm53flash_rep2",
        "logs": ["p5/p5_census_glm53flash_rep2.log"],
        "vendor": "glm",
    },
    "A1b": {
        "run_id": "p5_census_glm53flash_rep3",
        "logs": ["p5/p5_census_glm53flash_rep3.log"],
        "vendor": "glm",
    },
}
BALANCE_MIN = 2.0
CHECK_SECONDS = 20
MAX_SECONDS = 4 * 3600

LIMIT_RE = re.compile(
    r"http\s*429|concurrency limit|insufficient|余额不足|arrearage|overdue|code[\"']?\s*:\s*1113",
    re.IGNORECASE,
)


def load_key(name):
    if not ENV_PATH.exists():
        return None
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:]
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'")
    return None


def deepseek_balance():
    import urllib.request

    key = load_key("EXP2_API_KEY")
    if not key:
        return None
    try:
        req = urllib.request.Request(
            "https://api.deepseek.com/user/balance",
            headers={"Authorization": "Bearer " + key},
        )
        d = json.loads(urllib.request.urlopen(req, timeout=20).read())
        return float(d["balance_infos"][0]["total_balance"])
    except Exception:
        return None


def pids_for(run_id):
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -match '%s' } | ForEach-Object { $_.ProcessId }"
        % run_id,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception:
        return []


def kill_run(tag, run_id):
    for pid in pids_for(run_id):
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        print(f"KILLED {tag} pid={pid}", flush=True)


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    return rows


def main():
    start = time.time()
    alerted = set()
    while time.time() - start < MAX_SECONDS:
        now = time.strftime("%H:%M:%S")
        bal = deepseek_balance()
        parts = [f"bal={bal}"]
        alerts = []

        for tag, cfg in RUNS.items():
            run_id = cfg["run_id"]
            log_dir = ROOT / "runs_p5" / run_id
            if not log_dir.exists():
                continue
            rows = read_jsonl(log_dir / "run_log.jsonl")
            noresp = sum(1 for r in rows if (r.get("n_calls") or 0) == 0)
            done = (log_dir / "run_summary.json").exists() and len(rows) >= 540
            parts.append(f"{tag}:{len(rows)}/540 noresp={noresp}{'(done)' if done else ''}")
            if done:
                continue

            tag_alerts = []
            if noresp > 0:
                tag_alerts.append(f"ALERT {tag}: {noresp} zero-response cells (n={len(rows)})")

            log_hit = None
            for rel in cfg["logs"]:
                p = ROOT / rel
                if not p.exists():
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")[-30000:]
                m = LIMIT_RE.search(text)
                if m:
                    log_hit = text[max(0, m.start() - 60): m.end() + 60].replace("\n", " ")
                    break
            if log_hit:
                tag_alerts.append(f"ALERT {tag}: rate-limit/balance in log: ...{log_hit}...")

            if cfg["vendor"] == "deepseek" and bal is not None and bal < BALANCE_MIN:
                tag_alerts.append(f"ALERT low DeepSeek balance {bal} < {BALANCE_MIN}")

            if tag_alerts:
                alerts.extend(tag_alerts)
                if tag not in alerted:
                    kill_run(tag, run_id)
                    alerted.add(tag)

        print(now, " | ".join(parts), flush=True)
        if alerts:
            print("!!! " + "\n!!! ".join(dict.fromkeys(alerts)), flush=True)

        running = [t for t, cfg in RUNS.items() if pids_for(cfg["run_id"])]
        if not running:
            all_complete = all(
                (ROOT / "runs_p5" / cfg["run_id"] / "run_summary.json").exists()
                for cfg in RUNS.values()
            )
            if alerts or all_complete:
                print("NO RUNNER PROCESS LEFT - EXIT", flush=True)
                return
        time.sleep(CHECK_SECONDS)


if __name__ == "__main__":
    main()
