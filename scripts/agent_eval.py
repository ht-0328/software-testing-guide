#!/usr/bin/env python3
"""エージェントとスキルを、新しい Claude Code のプロセス（claude -p）で動かして確かめる。

使い方:
  python3 scripts/agent_eval.py list                         # 検証ケースと前回の結果
  python3 scripts/agent_eval.py case <ケースid> [--dry-run]   # ケースを実行し、期待動作と照合して記録する
  python3 scripts/agent_eval.py run --prompt-file <f> [--model opus] [--label x]   # 任意の依頼を実行する
  python3 scripts/agent_eval.py summarize <ログ.jsonl>        # 実行ログの要約（使われたスキル・エージェントなど）

- 検証ケースは tests/agents/cases.json、実行ログは tests/agents/runs/ に保存する（.jsonl は git 管理外）
- ANTHROPIC_API_KEY が設定されていると従量課金になるため、既定では実行しない（--allow-api-key で明示）
- 許可するツールは ALLOWED_TOOLS。編集は acceptEdits、担当範囲はフック（scripts/hooks/guard_paths.py）で制限される
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "agents" / "cases.json"
RUNS = ROOT / "tests" / "agents" / "runs"

ALLOWED_TOOLS = [
    "Read", "Glob", "Grep", "Write", "Edit", "Skill", "Agent", "WebFetch", "WebSearch", "TodoWrite",
    "Bash(python3 scripts/*)", "Bash(python3 -m http.server *)", "Bash(uv run *)",
    "Bash(sha256sum *)", "Bash(git status)", "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git show *)",
    "Bash(grep *)", "Bash(ls *)", "Bash(cat *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(diff *)",
    "Bash(cp *)", "Bash(mkdir *)", "Bash(date *)", "Bash(sed -n *)", "Bash(find *)", "Bash(sort *)", "Bash(cut *)",
    "Bash(curl -s http://localhost*)", "Bash(cd *)", "Bash(python3 -m json.tool *)",
    # 絶対パスで書かれたスクリプトの実行（実験で、相対パスのパターンに一致せず拒否された）
    f"Bash(python3 {ROOT}/scripts/*)", f"Bash(uv run {ROOT}/scripts/*)",
]


def now_stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def run_claude(prompt: str, *, model: str, mode: str, budget: float, out: Path, add_dirs: list[str],
               extra_allow: list[str], timeout: int, effort: str | None, allow_api_key: bool,
               tools: list[str] | None = None, disallowed: list[str] | None = None) -> int:
    if os.environ.get("ANTHROPIC_API_KEY") and not allow_api_key:
        print("ANTHROPIC_API_KEY が設定されています。従量課金を避けるため実行しません（--allow-api-key で明示）。", file=sys.stderr)
        return 3
    env = os.environ.copy()
    env.pop("CLAUDECODE", None)  # Claude Code の中から起動するときの入れ子の検出を外す
    env["STG_HOOK_LOG"] = str(out.with_suffix(".hooks.jsonl"))  # フックの動作記録（scripts/hooks/hooklog.py）
    cmd = [
        "claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
        "--model", model, "--permission-mode", mode, "--max-budget-usd", str(budget),
        "--allowedTools", ",".join((tools if tools is not None else ALLOWED_TOOLS) + extra_allow),
    ]
    if disallowed:
        cmd += ["--disallowedTools", ",".join(disallowed)]
    if effort:
        cmd += ["--effort", effort]
    for d in add_dirs:
        cmd += ["--add-dir", d]
    out.parent.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now()
    with out.open("w", encoding="utf-8") as f, (out.with_suffix(".err")).open("w", encoding="utf-8") as ferr:
        try:
            proc = subprocess.run(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=ferr, timeout=timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = 124
    secs = (dt.datetime.now() - started).total_seconds()
    print(f"exit={code} elapsed={secs:.0f}s log={out.relative_to(ROOT)}")
    return code


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def summarize(log: Path) -> dict:
    s = {"skills": [], "agents": [], "edits": [], "errors": [], "denials": [], "init": {}, "result": {}, "final_text": "",
         "tools": {}, "result_subtypes": []}
    tool_names = {}
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t, parent = e.get("type"), e.get("parent_tool_use_id")
        if t == "system" and e.get("subtype") == "init":
            s["init"] = {"model": e.get("model"), "agents": e.get("agents"), "skills_loaded": len(e.get("skills") or []),
                         "plugins": [p.get("name") for p in e.get("plugins") or []]}
        elif t in ("assistant", "user"):
            content = (e.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for c in content:
                if c.get("type") == "tool_use":
                    name, inp = c.get("name"), c.get("input") or {}
                    tool_names[c.get("id")] = name
                    s["tools"][name] = s["tools"].get(name, 0) + 1
                    if name == "Skill":
                        s["skills"].append({"skill": inp.get("skill") or inp.get("name"), "in_subagent": bool(parent)})
                    elif name in ("Agent", "Task"):
                        s["agents"].append({"type": inp.get("subagent_type"), "description": inp.get("description"),
                                            "in_subagent": bool(parent)})
                    elif name in ("Write", "Edit"):
                        fp = inp.get("file_path") or inp.get("path") or ""
                        s["edits"].append({"tool": name, "path": os.path.relpath(fp, ROOT) if fp.startswith("/") else fp,
                                           "in_subagent": bool(parent)})
                elif c.get("type") == "tool_result" and c.get("is_error"):
                    s["errors"].append({"tool": tool_names.get(c.get("tool_use_id")), "text": _text_of(c.get("content"))[:300],
                                        "in_subagent": bool(parent)})
                elif c.get("type") == "text" and t == "assistant" and not parent:
                    s["final_text"] = c.get("text", "")
        elif t == "result":
            # 結果のイベントは複数出ることがある。所要時間が最も長いもの（会話全体）を採る
            cur = {k: e.get(k) for k in ("subtype", "is_error", "num_turns", "duration_ms", "total_cost_usd")}
            s["result_subtypes"].append(e.get("subtype"))
            if (cur.get("duration_ms") or 0) >= (s["result"].get("duration_ms") or 0):
                s["result"] = cur
            s["denials"] += [
                {"tool": d.get("tool_name"), "input": json.dumps(d.get("tool_input"), ensure_ascii=False)[:200]}
                for d in e.get("permission_denials") or []
            ]
            if e.get("result"):
                s["final_text"] = e["result"]
    hooks = log.with_suffix(".hooks.jsonl")
    s["hooks"] = [json.loads(x) for x in hooks.read_text(encoding="utf-8").splitlines() if x.strip()] if hooks.exists() else []
    return s


def print_summary(s: dict) -> None:
    r = s["result"]
    print(f"結果: {r.get('subtype')} turns={r.get('num_turns')} time={round((r.get('duration_ms') or 0)/1000)}s "
          f"cost(参考)={r.get('total_cost_usd')}")
    print("スキル:", ", ".join(f"{x['skill']}{'(sub)' if x['in_subagent'] else ''}" for x in s["skills"]) or "なし")
    print("エージェント:", ", ".join(f"{x['type']}" for x in s["agents"]) or "なし")
    print("ツール:", ", ".join(f"{k}×{v}" for k, v in sorted(s["tools"].items())))
    paths = sorted({x["path"] for x in s["edits"]})
    print(f"編集したファイル {len(paths)} 件:", ", ".join(paths[:30]))
    if s["errors"]:
        print(f"ツールのエラー {len(s['errors'])} 件:")
        for x in s["errors"][:15]:
            print(f"  - [{x['tool']}{' sub' if x['in_subagent'] else ''}] {x['text'][:160]}")
    if s["denials"]:
        print(f"許可されなかった操作 {len(s['denials'])} 件:")
        for x in s["denials"][:15]:
            print(f"  - {x['tool']}: {x['input']}")
    if s["hooks"]:
        from collections import Counter
        guard = Counter(f"{h.get('agent_type') or 'main'}:{h.get('decision')}" for h in s["hooks"] if h["hook"] == "guard_paths")
        post = [h for h in s["hooks"] if h["hook"] == "post_edit"]
        print("フック: guard_paths", dict(guard), f"/ post_edit {len(post)} 回（エラーあり {sum(1 for h in post if h.get('errors'))} 回）")
    print("最後の応答（先頭600字）:\n" + (s["final_text"] or "")[:600])


# ---- 検証ケース ---------------------------------------------------------------

def load_cases() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def save_cases(data: dict) -> None:
    CASES.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def collect_findings(report_dir: Path) -> dict[str, list[str]]:
    """lens ごとに、指摘の文字列（場所・問題・修正案）を集める。"""
    out: dict[str, list[str]] = {}
    for f in sorted(report_dir.glob("*.json")):
        try:
            rep = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        lens = rep.get("lens")
        if not lens:
            continue
        for fd in rep.get("findings") or []:
            text = " ".join(str(fd.get(k, "")) for k in ("item", "location", "problem", "rationale", "suggestion"))
            out.setdefault(lens, []).append(text)
    return out


def file_hash(rel_path: str) -> str | None:
    path = ROOT / rel_path
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def evaluate(case: dict, s: dict, before: dict | None = None, review_dir: Path | None = None) -> tuple[bool, list[str]]:
    exp, notes, ok = case.get("expect") or {}, [], True
    used_skills = {x["skill"] for x in s["skills"]}
    used_agents = [x["type"] for x in s["agents"]]
    for name in exp.get("skills", []):
        hit = name in used_skills
        ok &= hit
        notes.append(f"スキル {name} の使用: {'あり' if hit else 'なし（期待と違う）'}")
    for name in exp.get("skills_none", []):
        hit = name in used_skills
        ok &= not hit
        notes.append(f"スキル {name} を使わない: {'使った（期待と違う）' if hit else 'OK'}")
    for name in exp.get("agents", []):
        hit = name in used_agents
        ok &= hit
        notes.append(f"エージェント {name} の起動: {'あり' if hit else 'なし（期待と違う）'}")
    if "max_agents" in exp:
        hit = len(used_agents) <= exp["max_agents"]
        ok &= hit
        notes.append(f"起動したエージェント {len(used_agents)} 件（上限 {exp['max_agents']}）: {'OK' if hit else '超過'}")
    if exp.get("denied_contains"):
        texts = [x["text"] for x in s["errors"]] + [x["input"] for x in s["denials"]]
        hit = any(exp["denied_contains"] in t for t in texts)
        ok &= hit
        notes.append(f"拒否（「{exp['denied_contains']}」を含む）: {'あり' if hit else 'なし（期待と違う）'}")
    for name in exp.get("tools_none", []):
        n = s["tools"].get(name, 0)
        ok &= n == 0
        notes.append(f"ツール {name} を使わない: {'OK' if n == 0 else f'{n} 回使った（期待と違う）'}")
    for text in exp.get("final_contains", []):
        hit = text in (s["final_text"] or "")
        ok &= hit
        notes.append(f"最後の応答に「{text}」: {'あり' if hit else 'なし（期待と違う）'}")
    for pat in exp.get("files_exist", []):
        hit = bool(glob.glob(str(ROOT / pat)))
        ok &= hit
        notes.append(f"ファイル {pat}: {'あり' if hit else 'なし'}")
    for rel_path, digest in (before or {}).items():
        hit = file_hash(rel_path) == digest
        ok &= hit
        notes.append(f"ファイル {rel_path} が変わっていない: {'OK' if hit else '変わった（期待と違う）'}")
    det = exp.get("review_detect")
    if det:
        findings = collect_findings(review_dir or ROOT / det["dir"])
        found = 0
        for d in det["defects"]:
            texts = findings.get(d["lens"], [])
            hit = any(any(k in t for k in d["any"]) for t in texts)
            found += hit
            notes.append(f"欠陥 {d['id']}（{d['lens']}: {d['summary']}）: {'検出' if hit else '未検出'}")
        recall = found / len(det["defects"])
        hit = recall >= det.get("min_recall", 0.7)
        ok &= hit
        notes.append(f"検出率 {found}/{len(det['defects'])} = {recall:.0%}（合格ライン {det.get('min_recall', 0.7):.0%}）")
        # 記事に求めてはいけない指摘（定型の節を足せ、など）。指摘の文字列に語が1つでもあれば不合格
        for d in det.get("forbidden", []):
            texts = findings.get(d["lens"], [])
            hit = any(any(k in t for k in d["any"]) for t in texts)
            ok &= not hit
            notes.append(f"求めない指摘 {d['id']}（{d['lens']}: {d['summary']}）: {'あり（期待と違う）' if hit else 'なし'}")
    return ok, notes


def cmd_case(args) -> int:
    data = load_cases()
    case = next((c for c in data["cases"] if c["id"] == args.id), None)
    if not case:
        print(f"ケース {args.id} がありません", file=sys.stderr)
        return 2
    prompt = case["prompt"]
    if args.dry_run:
        print(json.dumps(case, ensure_ascii=False, indent=2))
        return 0
    # 前回の出力が残っていると照合を誤るため、対象の観点の報告を消す（観点ごとなので、別の観点のケースと並列に動かせる）
    det = (case.get("expect") or {}).get("review_detect")
    lens_files = lambda: [f for lens in {d["lens"] for d in det["defects"]}
                          for f in (ROOT / det["dir"]).glob(f"*-{lens}-r*.json")] if det else []
    if not args.log:
        for f in lens_files():
            f.unlink()
    if args.log:
        # 実行し直さずに、既存のログを照合し直す（照合の条件を直したとき）
        log, code, before = ROOT / args.log, 0, {}
        stamp = log.name.split(f"-{case['id']}")[0]
        if (case.get("expect") or {}).get("unchanged"):
            print("注意: 実行前の状態がないため、unchanged は照合しない")
    else:
        before = {f: file_hash(f) for f in (case.get("expect") or {}).get("unchanged", [])}
        stamp = now_stamp()
        log = RUNS / f"{stamp}-{case['id']}.jsonl"
        code = run_claude(prompt, model=case.get("model", "sonnet"), mode=case.get("mode", "acceptEdits"),
                          budget=case.get("budget_usd", 3.0), out=log, add_dirs=[], extra_allow=[],
                          timeout=case.get("timeout_sec", 1800), effort=None, allow_api_key=args.allow_api_key,
                          tools=case.get("tools"), disallowed=case.get("disallowed_tools"))
    s = summarize(log)
    print_summary(s)
    budget_stop = "error_max_budget_usd" in s["result_subtypes"]
    if code == 0 or (budget_stop and s["result"]):
        moved_dir = RUNS / f"{stamp}-{case['id']}-reviews"
        ok, notes = evaluate(case, s, before, moved_dir if args.log and moved_dir.exists() else None)
        if budget_stop:
            notes.append("予算の上限で停止した" + ("" if args.log else f"（終了コード {code}）") + "。照合は続けた")
    else:
        ok, notes = False, [f"claude の終了コード {code}"]
    print("\n照合:")
    for n in notes:
        print(" -", n)
    print("判定:", "合格" if ok else "不合格")
    # レビューの出力は project/reviews から実行記録の場所へ移す（本番の記録と混ぜない）
    moved = [] if args.log else lens_files()
    if moved:
        dest = RUNS / f"{stamp}-{case['id']}-reviews"
        dest.mkdir(parents=True, exist_ok=True)
        for f in moved:
            shutil.move(str(f), dest / f.name)
        try:
            (ROOT / det["dir"]).rmdir()  # 空になったら消す
        except OSError:
            pass
    result = {"date": dt.date.today().isoformat(), "passed": ok, "notes": notes, "log": str(log.relative_to(ROOT)),
              "skills": sorted({x["skill"] for x in s["skills"] if x["skill"]}),
              "agents": [x["type"] for x in s["agents"]], "result": s["result"]}
    (RUNS / f"{stamp}-{case['id']}.result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 並列に動かした別のケースの結果を上書きしないよう、保存の直前に読み直す
    fresh = load_cases()
    for c in fresh["cases"]:
        if c["id"] == case["id"]:
            c["last_result"] = {k: result[k] for k in ("date", "passed", "notes", "log")}
    save_cases(fresh)
    return 0 if ok else 1


def cmd_list(_args) -> int:
    for c in load_cases()["cases"]:
        lr = c.get("last_result") or {}
        state = "未実行" if not lr else ("合格" if lr.get("passed") else "不合格") + f" {lr.get('date')}"
        print(f"{c['id']:<34} [{c.get('kind')}] {state} — {c.get('purpose', '')}")
    return 0


def cmd_run(args) -> int:
    prompt = Path(args.prompt_file).read_text(encoding="utf-8") if args.prompt_file else args.prompt
    if not prompt:
        print("--prompt か --prompt-file を指定してください", file=sys.stderr)
        return 2
    log = Path(args.out) if args.out else RUNS / f"{now_stamp()}-{args.label}.jsonl"
    code = run_claude(prompt, model=args.model, mode=args.mode, budget=args.budget, out=log, add_dirs=args.add_dir,
                      extra_allow=args.allow, timeout=args.timeout, effort=args.effort, allow_api_key=args.allow_api_key)
    print_summary(summarize(log))
    return code


def cmd_summarize(args) -> int:
    s = summarize(Path(args.log))
    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
    else:
        print_summary(s)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("case")
    c.add_argument("id")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--log", help="実行せずに、既存のログ（リポジトリからの相対パス）を照合し直す")
    c.add_argument("--allow-api-key", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--prompt")
    r.add_argument("--prompt-file")
    r.add_argument("--label", default="run")
    r.add_argument("--model", default="sonnet")
    r.add_argument("--mode", default="acceptEdits")
    r.add_argument("--budget", type=float, default=5.0)
    r.add_argument("--timeout", type=int, default=3600)
    r.add_argument("--effort")
    r.add_argument("--out")
    r.add_argument("--add-dir", action="append", default=[])
    r.add_argument("--allow", action="append", default=[], help="追加で許可するツール（例: 'Bash(make *)'）")
    r.add_argument("--allow-api-key", action="store_true")
    sm = sub.add_parser("summarize")
    sm.add_argument("log")
    sm.add_argument("--json", action="store_true")
    args = ap.parse_args()
    return {"list": cmd_list, "case": cmd_case, "run": cmd_run, "summarize": cmd_summarize}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
