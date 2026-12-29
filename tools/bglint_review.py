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
    return f"""<h2>{escape(job["name"])}　·　径向候选{label}</h2>
    <p>原选择 {original}　·　手动指定 {manual}　·　待导出 {final}<br>
    严格拦截原因　{BLOCK[d["blocked_by"]]}<br>整张回退参数 <code>--single {escape(job["name"])}</code></p>"""
