"""Collect cv-skill's deliverables without reproducing its authoring or review process."""
from pathlib import Path


def collect(root, task, result, validate_pdf):
    if result.get("reviewed") is not True or task["format"] != "pdf":
        raise ValueError("请先由 cv-skill 完成审核，交付 PDF 和源码后再提交 reviewed=true")

    output = Path(task["workspace"]) / "output"
    pdf = output / "resume.pdf"
    tex = output / "resume.tex"
    cls = output / "common/resume.cls"
    for path in (pdf, tex, cls):
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"请核对本次简历的交付文件，不能缺失、为空或指向外部路径：{path.name}")

    # Only offer the bundled document class as downloadable source. Never run TeX here.
    if cls.read_bytes() != (root / "templates/common/resume.cls").read_bytes():
        raise ValueError("简历文档类与随附版本不符，请核对来源")
    validate_pdf(pdf.read_bytes(), ".pdf")
    return pdf, {"tex_path": str(tex), "class_path": str(cls)}
