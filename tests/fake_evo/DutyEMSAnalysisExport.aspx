<!doctype html><html><body>
<form id="form1" method="post" action="/export">
<select name="ddlType"><option>Summary</option><option>Detail</option></select>
<select name="ddlBranch"><option>All except Preston</option><option>Coventry</option><option>Test, Alpha</option></select>
<select name="ddlArea"><option>Coventry</option><option>All</option></select>
<select name="ddlBy"><option>Carer</option><option>Customer</option></select>
<input type="text" name="txtStartDate" value="">
<input type="text" name="txtEndDate" value="">
<input type="image" name="btnExport" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="Export">
</form>
<script>
const KEY='lca_fake_state';
const st = JSON.parse(sessionStorage.getItem(KEY) || '{"values":{},"postbacks":[]}');
const LABEL = {ddlType:'Type', ddlBranch:'Branch', ddlArea:'Area', ddlBy:'By', txtStartDate:'Start', txtEndDate:'End'};
for (const el of document.querySelectorAll('select,input[type=text]')) {
  if (st.values[el.name] !== undefined) el.value = st.values[el.name];
  el.addEventListener('change', () => {           // imitates an ASP.NET auto-postback
    st.values[el.name] = el.value; st.postbacks.push(LABEL[el.name]);
    sessionStorage.setItem(KEY, JSON.stringify(st));
    setTimeout(() => location.reload(), 200);
  });
}
window.lcaPostbacks = () => st.postbacks;
</script></body></html>
