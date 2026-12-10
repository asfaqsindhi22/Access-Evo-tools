"""Sets Care Planning form fields by component id, and submits.

Values go in as an evaluate() argument, never pasted into JS. Problems carry ids only.
"""
import datetime as dt

from lca.cp import selectors as cs


class FormNotSaved(Exception):
    pass


class FormProblems(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def evo_date(d: dt.date) -> str:
    return d.strftime("%d/%b/%Y")


FIELD_IDS_JS = r"""
root => {
  const scope = root ? document.querySelector(root) : document;
  if (!scope) return [];
  const out = [];
  for (const e of scope.querySelectorAll('[id^="form_component_"], [id^="textarea_form_component_"]')) {
    let cid;
    if (e.type === 'checkbox' || e.type === 'radio') {
      const m = (e.name || '').match(/form_component_(\d+_\d+)/); cid = m && m[1];
    } else {
      const m = e.id.match(/^(?:textarea_)?form_component_(\d+_\d+)$/); cid = m && m[1];
    }
    if (cid && !out.includes(cid)) out.push(cid);
  }
  return out;
}
"""

HELPERS_JS = r"""
ops => {
  const problems = [];
  const fire = e => {
    e.dispatchEvent(new Event('input', {bubbles: true}));
    e.dispatchEvent(new Event('change', {bubbles: true}));
    if (window.jQuery) window.jQuery(e).trigger('change');
  };
  const el = cid => document.getElementById('textarea_form_component_' + cid) || document.getElementById('form_component_' + cid);
  const S = (cid, value) => {
    const e = el(cid);
    if (!e) { problems.push('MISSING ' + cid); return; }
    if (e.tagName === 'SELECT') {
      const want = String(value).trim().toLowerCase();
      const opt = [...e.options].find(o => o.text.trim().toLowerCase() === want);
      if (!opt) { problems.push('NOOPT ' + cid); return; }
      e.value = opt.value;
    } else {
      const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(e, String(value));
    }
    fire(e);
  };
  const G = (cid, idx) => {
    const boxes = [...document.querySelectorAll('input[name="form_component_' + cid + '"], input[name^="form_component_' + cid + '["]')]
      .filter(b => b.type === 'checkbox' || b.type === 'radio');
    if (!boxes.length) { problems.push('MISSING ' + cid); return; }
    const want = new Set(idx.map(Number));
    boxes.forEach((b, i) => { const on = want.has(i); if (b.checked !== on) { b.checked = on; fire(b); } });
    if ([...want].some(i => i >= boxes.length)) problems.push('NOOPT ' + cid);
  };
  for (const [kind, cid, value] of ops) {
    if (kind === 'S') S(cid, value); else if (kind === 'G') G(cid, value); else problems.push('BADOP ' + cid);
  }
  return problems;
}
"""


def field_ids(page, within: str | None = None) -> list[str]:
    return page.evaluate(FIELD_IDS_JS, within)


def set_fields(page, ops: list[tuple]) -> None:
    problems = page.evaluate(HELPERS_JS, [list(op) for op in ops])
    if problems:
        raise FormProblems(problems)


def _back_on_group(url: str, back_group: int) -> bool:
    return (f"serviceDataGroupId={back_group}" in url
            and "new_case_form" not in url and "edit_submitted_form" not in url)


def submit(page, back_group: int, timeout_s: int = 30) -> None:
    """Clicks Submit and waits to land back on the group page. Anything else means not saved."""
    page.locator(cs.SUBMIT).first.click()
    try:
        page.wait_for_url(lambda u: _back_on_group(u, back_group), timeout=timeout_s * 1000)
    except Exception:
        raise FormNotSaved("Care Planning did not confirm the save") from None
