"""Local handoff to cv-skill. Only the reviewed PDF is a mail attachment."""
import json
import re
import shutil
from pathlib import Path


def prepare(root, workspace, student, language):
    templates = {"zh": "zh/standard", "en": "research/ats"}
    if not isinstance(language, str) or language not in templates:
        raise ValueError("简历语言须为 zh 或 en")
    (workspace / "input").mkdir()
    (workspace / "input/student.json").write_text(
        json.dumps(student, ensure_ascii=False, indent=2), encoding="utf-8")
    (workspace / "work/common").mkdir(parents=True)
    (workspace / "output").mkdir()
    shutil.copyfile(root / "templates/common/resume.cls", workspace / "work/common/resume.cls")
    return {"template": str(root / "templates" / templates[language] / "resume.tex")}


def _read(workspace, relative):
    path = workspace / relative
    if not path.is_file() or path.resolve() != path or not path.stat().st_size:
        raise ValueError(f"请在本次简历工作目录内完成 {relative}，不能使用外部文件或链接")
    return path.read_bytes()


def _evidence(markdown):
    header = ["Claim", "Source artifact", "Source locator", "Raw wording or user confirmation",
              "State", "Final handling"]
    evidence = []
    in_table = False
    for line in markdown.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if cells == header:
            in_table = True
            continue
        if not in_table or all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if len(cells) != len(header):
            raise ValueError("请核对 claim-source-map.md 的六列来源表")
        state = cells[4].strip("`")
        if state == "missing-blocking":
            raise ValueError("还有待确认的关键事实，请先更新来源表")
        if state in ("needs-confirmation", "omitted-unresolved"):
            continue
        if state != "resolved" or not all(cells):
            raise ValueError("请核对来源状态、原文、定位和采用方式")
        evidence.append(cells[3])
    if not evidence:
        raise ValueError("claim-source-map.md 缺少可用的 resolved 来源记录")
    return "\n".join(evidence)


def collect(root, task, result, validate_pdf):
    """Register the validated upstream output. Never run supplied TeX as a program."""
    workspace = Path(task["workspace"]).resolve()
    if result.get("reviewed") is not True or task["format"] != "pdf":
        raise ValueError("请用 cv-skill 完成简历制作、核对和编译后提交 reviewed=true")
    for name in ("extracted.md", "requirements-summary.md", "review.md"):
        if not _read(workspace, "work/" + name).strip():
            raise ValueError(f"请完成 work/{name}")
    evidence = _evidence(_read(workspace, "work/claim-source-map.md").decode("utf-8-sig"))
    source = _read(workspace, "output/resume.tex")
    cls = _read(workspace, "output/common/resume.cls")
    if (source != _read(workspace, "work/resume.tex")
            or cls != _read(workspace, "work/common/resume.cls")
            or cls != (root / "templates/common/resume.cls").read_bytes()):
        raise ValueError("请用上游原版文档类和已复核的源码重新打包简历")
    tex = source.decode("utf-8-sig")
    if (r"\documentclass{common/resume}" not in tex or r"\placeholder" in tex
            or "[confirm]" in tex):
        raise ValueError("请核对简历文档类并清除未确认的占位内容")

    raw = _read(workspace, "output/resume.pdf")
    pdf = validate_pdf(raw, ".pdf")
    if len(pdf.pages) > 2:
        raise ValueError("cv-skill 简历应为 1 至 2 页")
    text = "\n".join(page.extract_text() for page in pdf.pages)
    if not text.strip() or "[confirm]" in text:
        raise ValueError("请检查简历 PDF 文字和待确认内容")
    numbers = r"\d+(?:\.\d+)?"
    if set(re.findall(numbers, text)) - set(re.findall(numbers, evidence)):
        raise ValueError("简历中有数字未出现在已核实的来源原文中，请核对来源表")

    folder = workspace / "output"
    path = folder / "resume.pdf"
    return path, {"tex_path": str(folder / "resume.tex"), "class_path": str(folder / "common/resume.cls")}
