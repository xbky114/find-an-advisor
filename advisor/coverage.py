"""Coverage decisions shared by discovery and the standard-library panel."""

FAILURE_LIMIT = 100


def coverage_summary(reports):
    failures = sum(len(r.get("failures", [])) for r in reports)
    complete = bool(reports) and failures < FAILURE_LIMIT and all(r.get("complete") for r in reports)
    status = "已核对目录" if complete else "未完成或目录总数待核实"
    return dict(failure_count=failures, complete=complete,
                status=f"{status}，合计 {failures} 个访问失败项")
