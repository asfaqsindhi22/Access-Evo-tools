<!doctype html><html><body>
<!-- Control ids, options and defaults as mapped on the real page (Claude in Chrome, 10/12/2026) -->
<form id="DutyList" method="post" action="/export">
<select id="ddlType" name="ddlType"><option selected>Summary</option><option>Detail</option></select>
<select id="ddlBranch" name="ddlBranch"><option selected>All</option><option>Warwickshire Branch</option><option>WCC/SL</option><option>Coventry Branch</option></select>
<select id="ddlBranchArea" name="ddlBranchArea"><option selected>All</option><option>Coventry Long Term</option></select>
<select id="ddlBy" name="ddlBy"><option>Customer</option><option>ServiceLocation</option><option selected>Employee</option></select>
<select id="ddlEmployee" name="ddlEmployee"><option>All</option></select>
<input type="text" id="txtDateStart" name="txtDateStart" value="">
<input type="text" id="txtDateEnd" name="txtDateEnd" value="">
<input type="image" id="btnExport" name="btnExport" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" title="Click to export data">
</form>
<script>
const KEY='lca_fake_state';
const st = JSON.parse(sessionStorage.getItem(KEY) || '{"values":{},"postbacks":[]}');
const LABEL = {ddlType:'Type', ddlBranch:'Branch', ddlBranchArea:'Area', ddlBy:'By', txtDateStart:'Start', txtDateEnd:'End'};
for (const el of document.querySelectorAll('select,input[type=text]')) {
  if (st.values[el.name] !== undefined) el.value = st.values[el.name];
  if (!LABEL[el.name]) continue;                     // ddlEmployee does not post back
  el.addEventListener('change', () => {              // imitates an ASP.NET auto-postback of the iframe
    st.values[el.name] = el.value; st.postbacks.push(LABEL[el.name]);
    sessionStorage.setItem(KEY, JSON.stringify(st));
    setTimeout(() => location.reload(), 200);
  });
}
window.lcaPostbacks = () => st.postbacks;
</script></body></html>
