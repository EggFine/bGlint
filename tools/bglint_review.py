"""Offline presentation of candidate checks and whole-material decisions.

No function here writes textures, selects a decoder or grants release permission.
"""

from html import escape

SINGLE = "single-xyz-r-v1"
RADIAL = "radial-xyz-peak-v1"
DECODERS = {SINGLE: "glintSingle", RADIAL: "glintRadial", None: None}
LABEL = {"pass": "未超限", "exceeded": "超限", "inconclusive": "证据不足"}
BLOCK = {
    "unavailable": "缺少有效纹理对，请修复后重测",
    "inconclusive": "复测证据不足",
    "exceeded": "径向候选超限，严格模式需明确选择单层",
    None: "无",
}


def decision(job):
    original = (job.get("binding") or {}).get("guarded")
    layout = job["layout"]
    flags = {c["status"] for c in job["checks"]}
    blocked = None
    if not layout:
        blocked = "unavailable"
    elif not job["manual_single"] and job["status"] != "pass":
        blocked = job["status"]
    return {
        "candidate": job["status"],
        "guarded": original,
        "manual": SINGLE if job["manual_single"] else None,
        "selected": layout,
        "radial_exceeded": "exceeded" in flags,
        "selected_exceeded": layout == RADIAL and "exceeded" in flags,
        "incomplete": "inconclusive" in flags,
        "blocked_by": blocked,
    }


def annotate(report):
    for job in report["jobs"]:
        job["decision"] = decision(job)
    choices = [j["decision"] for j in report["jobs"]]
    report["summary"] = {
        "materials": len(choices),
        "guarded_radial": sum(c["guarded"] == RADIAL for c in choices),
        "selected_radial": sum(c["selected"] == RADIAL for c in choices),
        "candidate_exceeded": sum(c["radial_exceeded"] for c in choices),
        "selected_exceeded": sum(c["selected_exceeded"] for c in choices),
        "incomplete": sum(c["incomplete"] for c in choices),
        "strict_blocked": sum(bool(c["blocked_by"]) for c in choices),
    }


def summary(report):
    s = report["summary"]
    return f"""<section><strong>{s["materials"]} 种材质　·　已选径向 {s["selected_radial"]}　·　径向候选超限 {s["candidate_exceeded"]}　·　选中且超限 {s["selected_exceeded"]}</strong>
    <p>证据不足 {s["incomplete"]}　·　严格模式拦截 {s["strict_blocked"]}。常规单层是比较基准。选用单层无法证明绝对画质达标。</p></section>"""


def details(job):
    d = job["decision"]
    label = LABEL[d["candidate"]]
    original = DECODERS[d["guarded"]] or "未知"
    manual = "常规单层" if d["manual"] else "无"
    final = DECODERS[d["selected"]] or "不可用"
    return f"""<h2 id="job-{escape(job["name"])}">{escape(job["name"])}　·　径向候选{label}</h2>
    <p>原选择 {original}　·　手动指定 {manual}　·　待导出 {final}<br>
    严格拦截原因　{BLOCK[d["blocked_by"]]}<br>整张回退参数 <code>--single {escape(job["name"])}</code></p>"""


def changes(report, baseline):
    """Compare by material and track identity. Never compare unrelated renders."""
    old = {j["name"]: j for j in baseline["jobs"]} if baseline else {}
    tracks = {t["name"]: t for t in report["tracks"]}
    prev = {t["name"]: t for t in baseline["tracks"]} if baseline else {}
    result = []
    for job in report["jobs"]:
        name = job["name"]
        other = old.pop(name, None)
        prior = {c["track"]: c for c in other["checks"]} if other else {}
        for check in job["checks"]:
            track = check["track"]
            before = prior.pop(track, None)
            causes, events = [], []
            if other:
                if job["layout"] != other["layout"]:
                    events.append("layout")
                if job["manual_single"] != other["manual_single"]:
                    events.append("override")
                for key in ("inputs", "options", "device", "peak_source", "guarded"):
                    if (job["binding"] or {}).get(key) != (other["binding"] or {}).get(
                        key
                    ):
                        causes.append(key)
                for key in sorted(
                    baseline["backend"].keys() | report["backend"].keys()
                ):
                    if baseline["backend"].get(key) != report["backend"].get(key):
                        causes.append(key)
            if not baseline:
                causes.append("no_baseline")
            elif not other:
                events.append("new_material")
            elif not before:
                events.append("new_track")
            elif track in prev:
                for field in ("mesh", "af", "samples", "repeat", "frames"):
                    if tracks[track][field] != prev[track][field]:
                        causes.append(field)
                if before["status"] != check["status"]:
                    events.append(
                        {
                            "exceeded": "new_failure",
                            "inconclusive": "lost",
                            "pass": "recovered",
                        }[check["status"]]
                    )
            delta = None
            if (
                before
                and "inconclusive" not in (check["status"], before["status"])
                and not causes
            ):
                a, b = before["runs"][0], check["runs"][0]
                if any(
                    a.get(k) != b.get(k)
                    for k in (
                        "resolution",
                        "renderer",
                        "distance",
                        "lighting",
                        "taa",
                        "texture_size",
                        "left",
                        "right",
                        "covered",
                        "overlap",
                    )
                ):
                    causes.append("conditions")
                else:
                    delta = {
                        k: [v - u for u, v in zip(a[k], b[k])]
                        for k in ("log_rmse", "delta_log_rmse")
                    }
            if (
                check["status"] == "inconclusive"
                or before
                and before["status"] == "inconclusive"
            ):
                causes.append("evidence")
            result.append(
                dict(
                    name=name,
                    track=track,
                    events=events,
                    changed=causes,
                    delta=delta,
                    previous=before["status"] if before else None,
                    current=check["status"],
                    previous_layout=other["layout"] if other else None,
                    layout=job["layout"],
                )
            )
        for missing, c in prior.items():
            result.append(
                dict(
                    name=name,
                    track=missing,
                    events=["removed_track"],
                    changed=[],
                    delta=None,
                    previous=c["status"],
                    current=None,
                    previous_layout=other["layout"],
                    layout=job["layout"],
                )
            )
    for name, j in old.items():
        result.append(
            dict(
                name=name,
                track=None,
                events=["removed_material"],
                changed=[],
                delta=None,
                previous=j["status"],
                current=None,
                previous_layout=j["layout"],
                layout=None,
            )
        )

    def order(r):
        if {"new_failure", "lost", "layout", "removed_track", "removed_material"} & set(
            r["events"]
        ):
            return 0
        if r["current"] in ("exceeded", "inconclusive"):
            return 1
        if r["events"] or r["changed"]:
            return 2
        return 3

    report["comparison"] = dict(
        baseline="published"
        if baseline and baseline["published"]
        else "report"
        if baseline
        else None,
        rows=sorted(result, key=order),
    )


TEXT = {
    "layout": "布局变化",
    "override": "指定变化",
    "new_material": "新材质",
    "new_track": "新轨迹",
    "new_failure": "新增超限",
    "lost": "失去证据",
    "recovered": "恢复通过",
    "removed_track": "轨迹已移除",
    "removed_material": "材质已移除",
    "no_baseline": "无基线",
    "evidence": "证据不足",
    "inputs": "输入",
    "options": "烘焙选项",
    "device": "设备",
    "guarded": "原选择",
    "peak_source": "单层来源",
    "cli": "烘焙器",
    "validator": "复核器",
    "studio": "工作台",
    "shader": "着色器",
    "browser": "浏览器",
    "software_requested": "软件后端",
    "repeats": "复测次数",
    "api": "图形接口",
    "mesh": "网格",
    "frames": "镜头或光路",
    "af": "过滤",
    "samples": "采样",
    "repeat": "平铺",
    "conditions": "渲染条件",
}


def attention(r):
    """Separate actionable decisions from routine recaptures of unchanged passes."""
    return bool(r["events"]) or r["current"] in ("exceeded", "inconclusive")


def action_list(report):
    """Export a small review queue, with no material inputs, paths or release authority."""
    jobs = {j["name"]: j["decision"] for j in report["jobs"]}
    rows = [r for r in report["comparison"]["rows"] if attention(r)]
    return {
        "schema": "bglint-attention-1",
        "baseline": report["comparison"]["baseline"],
        "materials": sorted({r["name"] for r in rows}),
        "rows": [dict(r, decision=jobs.get(r["name"])) for r in rows],
    }


def download(data):
    import json
    from base64 import b64encode

    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    return "data:application/json;base64," + b64encode(text.encode()).decode()


def comparison_table(report):
    comparison = report["comparison"]
    base = {
        None: "未指定基线",
        "published": "对比已发布批次",
        "report": "对比历史复核报告，未发布",
    }[comparison["baseline"]]
    queue = action_list(report)
    head = f"""<h2>逐轨迹变化　·　{base}</h2>
    <p>候选状态与最终选择分列。仅在条件一致时显示首轮径向 RMSE 相对上次的绝对差值。可点击材质名复现轨迹。</p>
    <style>
    #focus:checked ~ .matrix .routine{{display:none}}
    #focus{{margin:1em .5em 1em 0;accent-color:#c6ed87}}
    #focus+label{{margin-right:1.5em;cursor:pointer}}
    .matrix tr:hover td{{background:#26353a}}
    .matrix .urgent td:first-child{{border-left:3px solid #ff9e62}}
    h2:target{{color:#c6ed87}}
    code{{overflow-wrap:anywhere}}
    </style>
    <input id="focus" type="checkbox"><label for="focus">只看重点　{len(queue["materials"])} 种材质 · {len(queue["rows"])} 条记录</label>
    <a download="attention.json" href="{download(queue)}">下载重点清单</a>
    <p>重点包含超限、证据不足及状态、选择或清单发生变化的记录。仅测量条件有变化且仍通过的记录保留在完整表中。</p>
    <div class="matrix"><table><thead><tr><th>材质 / 轨迹</th><th>候选判断</th><th>解码器</th><th>事件 / 条件变化</th><th>高光 / 帧间</th></tr></thead><tbody>"""
    body = []
    for r in comparison["rows"]:
        name = escape(r["name"])
        track = escape(r["track"] or "—")
        anchor = f'<a href="#job-{name}">{name}</a>' if r["current"] else name
        delta = r["delta"]
        diff = (
            " / ".join(f"{delta[k][1]:+.4g}" for k in ("log_rmse", "delta_log_rmse"))
            if delta
            else "—"
        )
        events = (
            "、".join(escape(TEXT.get(k, k)) for k in r["events"] + r["changed"]) or "—"
        )
        decision = " → ".join(
            DECODERS[k] or "—" for k in (r["previous_layout"], r["layout"])
        )
        prev = LABEL.get(r["previous"], "—")
        now = LABEL.get(r["current"], "—")
        kind = "urgent" if attention(r) else "routine"
        body.append(
            f'<tr class="{kind}"><td>{anchor}<br>{track}</td><td class="{r["current"]}">{prev} → {now}</td><td>{decision}</td><td>{events}</td><td>{diff}</td></tr>'
        )
    return head + "".join(body) + "</tbody></table></div>"


def track_link(track):
    url = download({"schema": "bglint-motion-1", "tracks": [track]})
    return f'<br><a href="{url}" download="motion-{escape(track["name"])}.json">下载复现轨迹</a>'
