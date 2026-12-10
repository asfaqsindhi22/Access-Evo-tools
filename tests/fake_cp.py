"""Fake Care Planning pages: cases list, Key Contacts group page and form 9187.

Built to match the structure Ash's Claude in Chrome walkthrough recorded (10/12/2026):
#casesTable_filter search, case_dashboard?id=N links, a#Table_1_1 "+" anchors with a
_showAddRowRequestImage spinner, "Select" first options, #btnSubmitDynamicForm.
"""
import html
import json
from urllib.parse import parse_qs, urlparse

# section -> (anchor id, [(field, column component id, kind)])
SECTIONS = {
    "nok": ("Table_1_1", [("name", 2, "text"), ("type", 3, "select"), ("emergency", 4, "select"), ("details", 26, "textarea")]),
    "medical": ("Table_8_6", [("name", 9, "text"), ("type", 10, "select"), ("details", 27, "textarea")]),
    "other": ("Table_20_10", [("name", 21, "text"), ("type", 22, "select"), ("details", 28, "textarea")]),
}
FIRST_ROW = {"nok": [2, 3, 4, 5], "medical": [7, 8, 9], "other": [11, 12, 13]}
OPTIONS = {
    ("nok", "type"): "Mother|Father|Sister|Brother|Husband|Wife|Daughter|Son|Niece|Nephew|Friend|Granddaughter|Grandson|Family|Other".split("|"),
    ("nok", "emergency"): ["No", "Yes"],
    ("medical", "type"): "GP|Nurse|Pharmacist|Key Holder|Other".split("|"),
    ("other", "type"): "Gas|Electric|Water|Benefit Inquiry|Care Quality Commission|Other".split("|"),
}


def _field_html(section, field, col, kind, n, value=""):
    fid = f"form_component_{col}_{n}"
    if kind == "text":
        return f'<input type="text" id="{fid}" name="{fid}" value="{html.escape(value)}">'
    if kind == "textarea":
        return f'<textarea id="textarea_{fid}" name="{fid}">{html.escape(value)}</textarea>'
    opts = ['<option value="">Select</option>'] + [
        f'<option value="{i}"{" selected" if o == value else ""}>{html.escape(o)}</option>'
        for i, o in enumerate(OPTIONS[(section, field)])]
    return f'<select id="{fid}" name="{fid}">{"".join(opts)}</select>'


def _row_html(section, nums, values=None):
    cols = SECTIONS[section][1]
    values = values or {}
    key = section + ":" + ",".join(f"{c}_{n}" for (_, c, _), n in zip(cols, nums))
    cells = "".join(f"<td>{_field_html(section, f, c, k, n, values.get(f, ''))}</td>" for (f, c, k), n in zip(cols, nums))
    return f'<tr>{cells}<td><input type="hidden" name="rowkey" value="{key}"></td></tr>'


def form_page(case_id, rows, action):
    counter = [10]
    parts = []
    for section, (anchor, cols) in SECTIONS.items():
        saved = [r for r in rows if r["section"] == section]
        body = []
        for i, r in enumerate(saved or [None]):
            if i == 0:
                nums = FIRST_ROW[section]
            else:
                nums = list(range(counter[0], counter[0] + len(cols))); counter[0] += len(cols)
            body.append(_row_html(section, nums, r))
        parts.append(f'<table id="{anchor}_Table" class="table">{"".join(body)}</table>'
                     f'<div class="table-add-row"><a id="{anchor}" href=""><img src="/btn_add.png" alt=""></a>'
                     f'<img id="{anchor}_showAddRowRequestImage" src="/spin.gif" style="display:none"></div>')
    templates = {s: {"cols": [[f, c, k] for f, c, k in cols]} for s, (_, cols) in SECTIONS.items()}
    return f"""<!doctype html><html><head><title>Key Contacts</title>
</head><body>
<form id="formToSubmit" method="post" action="{action}">
<input type="hidden" name="caseId" value="{case_id}">
{''.join(parts)}
<button id="btnSubmitDynamicForm" name="btnSave" type="submit">Submit</button>
</form>
<script>
const T = {json.dumps(templates)}, OPTS = {json.dumps({f"{s}|{f}": o for (s, f), o in OPTIONS.items()})};
let counter = {counter[0]};
function cell(s, f, c, k, n) {{
  const id = 'form_component_' + c + '_' + n;
  if (k === 'text') return '<input type="text" id="' + id + '" name="' + id + '">';
  if (k === 'textarea') return '<textarea id="textarea_' + id + '" name="' + id + '"></textarea>';
  return '<select id="' + id + '" name="' + id + '"><option value="">Select</option>' +
    OPTS[s + '|' + f].map((o, i) => '<option value="' + i + '">' + o + '</option>').join('') + '</select>';
}}
const ANCH = {json.dumps({s: a for s, (a, _) in SECTIONS.items()})};
for (const [s, a] of Object.entries(ANCH)) {{
  document.getElementById(a).addEventListener('click', ev => {{
    ev.preventDefault();
    const spin = document.getElementById(a + '_showAddRowRequestImage');
    spin.style.display = '';
    setTimeout(() => {{
      const cols = T[s].cols, nums = cols.map(() => counter++);
      const tr = document.createElement('tr');
      tr.innerHTML = cols.map((c, i) => '<td>' + cell(s, c[0], c[1], c[2], nums[i]) + '</td>').join('') +
        '<td><input type="hidden" name="rowkey" value="' + s + ':' + cols.map((c, i) => c[1] + '_' + nums[i]).join(',') + '"></td>';
      document.getElementById(a + '_Table').appendChild(tr);
      spin.style.display = 'none';
    }}, 400);
  }});
}}
</script></body></html>"""


def group_page(case_id, has_form, delay_ms=0, button=True, extra_forms=0):
    links = "".join(f'<a href="/edit_submitted_form?submittedFormId={70 + i}{case_id}">Edit</a>'
                    for i in range(1 + extra_forms)) if has_form else ""
    btn = (f'<button id="addNewFormBtn" onclick="location.href=\'/new_case_form?caseId={case_id}&serviceDataGroupId=3140&formId=9187\'">'
           f'Add Key Contacts Form</button>') if button else ""
    if delay_ms:  # the list arrives later, like a DataTables/AJAX list
        return (f'<!doctype html><html><body><h1>Key Contacts</h1><div id="lst"></div>{btn}<script>'
                f'setTimeout(() => document.getElementById("lst").innerHTML = {json.dumps(links)}, {delay_ms});</script></body></html>')
    return f'<!doctype html><html><body><h1>Key Contacts</h1>{links}{btn}</body></html>'


def cases_page(cases):
    rows = "".join(f'<tr><td><a href="/eoutcomeservice/branch/case_dashboard?id={c["id"]}">{html.escape(c["name"])}</a></td></tr>' for c in cases)
    return f"""<!doctype html><html><body>
<div id="casesTable_filter"><label>Search:<input type="search"></label></div>
<table id="casesTable"><tbody>{rows}</tbody></table>
<script>
const all = [...document.querySelectorAll('#casesTable tbody tr')];
document.querySelector('#casesTable_filter input').addEventListener('input', ev => {{
  const q = ev.target.value.toLowerCase().split(/\s+/).filter(Boolean);  // DataTables smart search
  setTimeout(() => {{ for (const tr of all) {{
    const keep = q.every(w => tr.textContent.toLowerCase().includes(w));
    if (keep && !tr.parentNode) document.querySelector('#casesTable tbody').appendChild(tr);
    if (!keep && tr.parentNode) tr.remove();
  }} }}, 250);
}});
</script></body></html>"""


def parse_submit(body: bytes):
    """Returns (case_id, rows) from a posted form. Rows with no name are dropped."""
    q = parse_qs(body.decode(), keep_blank_values=True)
    case_id = q["caseId"][0]
    rows = []
    for key in q.get("rowkey", []):
        section, ids = key.split(":")
        cols = SECTIONS[section][1]
        row = {"section": section, "name": "", "type": "", "emergency": "", "details": ""}
        for (field, _, kind), cid in zip(cols, ids.split(",")):
            v = q.get(f"form_component_{cid}", [""])[0].replace("\r\n", "\n")
            if kind == "select" and v != "":
                v = OPTIONS[(section, field)][int(v)]
            row[field] = v
        if row["name"].strip():
            rows.append(row)
    return case_id, rows


def route_get(fake, path):
    """Returns HTML for a Care Planning path, or None if the path isn't one of ours."""
    u = urlparse(path)
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    if u.path == "/eoutcomeservice/branch" and q.get("serviceId") == "340":
        return cases_page(fake.cases)
    if u.path == "/case_data_group":
        return group_page(q["caseId"], q["caseId"] in fake.key_contacts, fake.group_delay_ms,
                          not fake.group_no_button, fake.extra_forms)
    if u.path == "/new_case_form":
        return form_page(q["caseId"], [], "/submit_form")
    if u.path == "/edit_submitted_form":
        cid = q["submittedFormId"][2:]
        return form_page(cid, fake.key_contacts.get(cid, []), "/submit_form")
    if u.path == "/eoutcomeservice/branch/case_dashboard":
        return f"<!doctype html><html><body>Case {html.escape(q.get('id', ''))}</body></html>"
    return None
