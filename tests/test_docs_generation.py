"""The generated documents must not contain unresolved placeholders or hand-typed numbers."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def test_templates_only_use_placeholders_and_contain_no_literal_results():
    for name in ("FINDINGS", "DEFENDING_THE_DESIGN"):
        text = (REPO / "docs" / "templates" / f"{name}.md.tpl").read_text(encoding="utf-8")
        assert "{{" in text
        body = re.sub(r"\{\{[A-Za-z0-9_]+\}\}", "", text)
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        # no decimal result numbers typed by hand (margins/ids like 0.05 are not used in the templates)
        assert not re.findall(r"\d+\.\d+", body), f"literal decimal in {name} template"


def test_every_template_placeholder_is_produced_by_the_build_script():
    script = (REPO / "scripts" / "build_final_report.py").read_text(encoding="utf-8")
    keys = set()
    for name in ("FINDINGS", "DEFENDING_THE_DESIGN"):
        keys |= set(re.findall(r"\{\{([A-Za-z0-9_]+)\}\}",
                               (REPO / "docs" / "templates" / f"{name}.md.tpl").read_text(encoding="utf-8")))
    produced = set(re.findall(r'V\["([A-Za-z0-9_]+)"\]\s*=', script))
    produced |= {"HP_summary", "ALL_EQUIV_sentence"}
    dynamic = {f"{a}_{m}" for a in ("FIFO", "PRIORITY", "HAPQ")
               for m in ("appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss",
                         "walkin_abandonment_rate", "appointment_loss_rate", "total_loss_rate", "service_rate", "avg_wait", "n_served")}
    dynamic |= {f"HP_{m}" for m in ("appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90",
                                     "walkin_promise_miss", "walkin_abandonment_rate", "appointment_loss_rate",
                                     "total_loss_rate")}
    dynamic |= {f"HP_{m}_verdict" for m in ("appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90",
                                             "walkin_promise_miss", "walkin_abandonment_rate", "appointment_loss_rate",
                                             "total_loss_rate")}
    missing = keys - produced - dynamic
    assert not missing, f"template placeholders the script never fills: {sorted(missing)}"


def test_render_fails_loudly_on_an_unresolved_placeholder():
    src = (REPO / "scripts" / "build_final_report.py").read_text(encoding="utf-8")
    start = src.index("def render(")
    end = src.index("for name in (\"FINDINGS\"")
    ns = {"re": re}
    exec(src[start:end], ns)
    assert ns["render"]("a {{x}} b", {"x": 1}) == "a 1 b"
    with pytest.raises(KeyError):
        ns["render"]("a {{y}}", {"x": 1})
