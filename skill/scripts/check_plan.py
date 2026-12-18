"""Offline checks for the 92k-store-drama storyboard format. No network or file writes."""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

PHONE = re.compile(r"(?<!\d)(?:(?:\+?86[- ]?)?1[3-9](?:[ \t-]?\d){9}|0\d{2,3}[- ]?\d{7,8}|400[- ]?\d{3}[- ]?\d{4})(?!\d)")
TICK = 0.001


def num(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("时间或积分应为有限非负数字")
    return value


def near(x, y):
    return abs(x - y) < TICK


def timeline(rows, name, errors):
    if not rows:
        raise ValueError(name + "不能为空")
    t, seen = 0, set()
    for row in rows:
        tag = str(row["id"])
        a, b = num(row["start"]), num(row["end"])
        if not tag or tag in seen:
            errors.append(name + "编号重复或为空 " + tag)
        seen.add(tag)
        if not near(t, a) or b <= a:
            errors.append(name + tag + " 时间不连续或倒置")
        t = b
    return t


def read_srt(path):
    blocks = re.split(r"\n[ \t]*\n+", path.read_text(encoding="utf-8-sig").strip())
    text = []
    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            raise ValueError("请提供按序号和时间行分组的 SRT")
        text.extend(lines[2:])
    return "\n".join(text)


def check_voices(data, errors, root=None, draft=False):
    rules = data.get("story_rules", {})
    cues = data.get("voice_cues")
    if cues is None and not rules:
        return
    lines = data["lines"]
    if not lines or not isinstance(cues, list) or len(cues) != len(lines):
        errors.append("声音表和对白必须逐行对应")
        return
    if rules.get("first_role") and lines[0][2] != rules["first_role"]:
        errors.append("开场发声人错误")
    shots = {str(s["id"]): s for s in data["vo"]}
    if any(w not in lines[0][3] for w in rules.get("opening_required", [])):
        errors.append("开场缺少指定关键词")
    track = "".join(row[3] for row in lines)
    scripts = [s["line"] for s in shots.values()] + [p["parameters"]["prompt"] for p in data["plans"]]
    if any(word in t for word in rules.get("forbidden", []) for t in [track] + scripts):
        errors.append("对白或生成提示词仍有已删除台词")
    order = 0
    for i, (cue, line) in enumerate(zip(cues, lines), 1):
        a, b, role, text = line
        shot = shots.get(str(cue["shot"]))
        source = cue["source"]
        if a < order or cue["line_no"] != i or role != cue["role"]:
            errors.append(f"第{i}句顺序或角色有误")
        order = a
        if not shot or not (shot["start"] <= a < shot["end"]) or text not in shot["line"]:
            errors.append(f"第{i}句起始镜号或镜内原文不匹配")
        if source not in {"sync", "ambient", "offscreen", "phone"} or cue["mouth"] != (role if source == "sync" else ""):
            errors.append(f"第{i}句声源与动嘴角色冲突")
        if shot and source=="sync":
            if cue.get("drive") and b>shot["end"]+TICK:
                errors.append(f"第{i}句同期声跨镜，请明确切走后的声源并拆分声音表")
            prompts=[shot.get("action",""),shot.get("prompt","")]
            for part in data["plans"]:
                if not part["start"]<=a<part["end"]:
                    continue
                prompt=part["parameters"]["prompt"]
                members=[s for s in data["vo"] if part["start"]<=s["start"]<part["end"]]
                # Avoid treating a listener or a different shot's direction as this speaker's.
                prompts.append(prompt.splitlines()[0] if len(members)>1 else prompt)
                marks=re.findall(r"(\d+(?:\.\d+)?)\s*[–—~-]\s*(\d+(?:\.\d+)?)\s*秒[，, ]+图\s*\d+([^\n]*)",prompt)
                prompts.extend(t for x,y,t in marks if float(x)<=a-part["start"]<float(y))
            conflict=r"全程无对白|(?<!额外)无对白|(?<!额外)无对话|全程静音|闭口不说话|嘴巴保持闭合|全程闭口|不许开口|独白后期配入"
            for clause in re.split(r"[。！？；\n]", "。".join(prompts)):
                if re.search(conflict,clause) and not (re.search("旁人|其他人|听者|路人|配角",clause) and not re.search("全程(?<!额外)无对白|(?<!额外)无对话",clause)):
                    errors.append(f"第{i}句要求同期开口，但提示词含闭口或禁对白指令")
                    break
            drive=cue.get("drive")
            if drive is not None and drive not in ("audio","native","reference"):
                errors.append(f"第{i}句的同期声驱动方式不支持")
            if drive in ("audio","reference"):
                name=cue.get("audio_file")
                if not name:
                    errors.append(f"第{i}句缺少已授权的声音文件")
                elif root:
                    path=(root/name).resolve()
                    if root not in path.parents:
                        errors.append(f"第{i}句参考声音超出制作目录")
                    elif not draft:
                        if not path.is_file() or not path.stat().st_size:
                            errors.append(f"第{i}句声音文件缺失或空白")
                        elif cue.get("audio_sha256") and hashlib.sha256(path.read_bytes()).hexdigest()!=cue["audio_sha256"]:
                            errors.append(f"第{i}句声音文件已变，须重新核对素材与报价")
            if drive=="native" and cue.get("audio_file"):
                errors.append(f"第{i}句原生生成不应声明用外部音频驱动")
        if a < num(rules.get("silent_until", {}).get(role, 0)):
            errors.append(f"第{i}句角色提前出声")
    for rule in rules.get("assignments", []):
        matches = [c for c, row in zip(cues, lines) if row[3] == rule["text"]]
        if not matches or any(c["role"] != rule["role"] or c["source"] != rule["source"] for c in matches):
            errors.append("指定台词的发声人或来源有误")


def check(args):
    data = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    vo, plans = data["vo"], data["plans"]
    errors = []
    end = timeline(vo, "镜头", errors)
    if not near(end, timeline(plans, "分段", errors)):
        errors.append("分段与全片总长不符")
    root = args.plan.resolve().parent
    visible = []
    for shot in vo:
        label = str(shot["id"])
        if not near(shot["end"] - shot["start"], num(shot["seconds"])):
            errors.append(label + " 镜长错误")
        visible.extend([shot.get(k, "") for k in ("line", "action", "title", "prompt")])
        path = (root / shot["file"]).resolve()
        if root not in path.parents:
            errors.append(label + " 图片路径超出制作目录")
        elif not args.draft:
            if not path.is_file() or not path.stat().st_size:
                errors.append(label + " 缺少图片或文件为空")
            else:
                print(label, hashlib.sha256(path.read_bytes()).hexdigest())
    total, unknown, cursor = 0, 0, 0
    for part in plans:
        tag, p = str(part["id"]), part["parameters"]
        prompt = p["prompt"]
        if not prompt.strip():
            errors.append(tag + " 缺少段提示词")
        visible.append(prompt)
        duration = num(p["duration_seconds"])
        stated = re.search(r"本段共\s*(\d+(?:\.\d+)?)\s*秒", prompt)
        if not near(duration, part["end"] - part["start"]) or (stated and not near(float(stated[1]), duration)):
            errors.append(tag + " 段时长与参数或提示词不符")
        first = cursor
        while cursor < len(vo) and vo[cursor]["end"] <= part["end"] + TICK:
            cursor += 1
        group = vo[first:cursor]
        if not group or not near(group[-1]["end"], part["end"]):
            errors.append(tag + " 请在镜头边界拆段")
        if part["files"] != [shot["file"] for shot in group]:
            errors.append(tag + " 参考图数量或顺序错误")
        marks = re.findall(r"(\d+(?:\.\d+)?)\s*[–—~-]\s*(\d+(?:\.\d+)?)\s*秒[，, ]+\s*图\s*(\d+)", prompt)
        if marks:
            if len(marks) != len(group):
                errors.append(tag + " 提示词的时间行数不符")
            for i, (mark, shot) in enumerate(zip(marks, group), 1):
                if int(mark[2]) != i or any(not near(float(mark[j]), shot[k] - part["start"]) for j, k in enumerate(("start", "end"))):
                    errors.append(f"{tag} 图{i} 段内编号或时间有误")
        if part.get("points") is None:
            unknown += 1
        else:
            total += num(part["points"])
    if args.budget is not None:
        if unknown:
            errors.append("有未报价段，无法确认预算")
        if total > num(args.budget):
            errors.append("计划合计超过预算")
    spoken = []
    for start, stop, role, line in data["lines"]:
        if num(start) >= num(stop) or stop > end + TICK:
            errors.append("对白时间越界或倒置")
        spoken.append(line)
    check_voices(data, errors, root, args.draft)
    visible.extend(spoken)
    last = data.get("last", "")
    if last and (not "".join(spoken).endswith(last) or last not in vo[-1]["line"] or last not in plans[-1]["parameters"]["prompt"]):
        errors.append("指定尾句与对白、末镜或末段提示词不一致")
    if args.srt:
        final = read_srt(args.srt)
        visible.append(final)
        if last and not final.replace("\n", "").endswith(last):
            errors.append("成片字幕尾句与指定原话不同")
    if data.get("no_phone") and any(PHONE.search(text) for text in visible):
        errors.append("可见文案或提示词疑似有电话，请复核")
    print(f"{len(vo)} 镜 / {len(plans)} 段 / {end:g} 秒 / 已填 {total:g} 积分 / 未填 {unknown} 段")
    if args.draft:
        print("草稿模式，未读取图片")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--budget", type=float)
    parser.add_argument("--srt", type=Path)
    try:
        problems = check(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        sys.exit(f"无法检查清单 {exc}")
    if problems:
        sys.exit("\n".join(problems))
    print("离线字段检查通过。请另验画面、声音、授权和实时报价。")
