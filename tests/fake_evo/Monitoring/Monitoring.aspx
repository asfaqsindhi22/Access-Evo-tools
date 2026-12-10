<!doctype html><html><head><title>Monitoring</title>
<style>ul ul{display:none} li:hover>ul{display:block}</style></head><body>
<script>if (localStorage.getItem('signedin')!=='1') location.href='/';</script>
<ul id="Header_RadTabStrip1"><li><a id="Header_RadTabStrip1_ctl04" href="#">Monitoring</a></li></ul>
<!-- second row: ASP.NET Menu with HOVER flyouts; leaf activated by CLICK -->
<ul class="horizontal rootGroup">
  <li><a id="Header_ctl06_m0" href="/Monitoring/Monitoring.aspx">Visit</a>
    <ul>
      <li><a id="Header_ctl06_m0_m0" href="/Monitoring/Monitoring.aspx">Monitoring</a></li>
      <li><a id="Header_ctl06_m0_m1" href="/Monitoring/Monitoring.aspx">EMS</a>
        <ul>
          <li><a id="Header_ctl06_m0_m1_m0" href="/Monitoring/Monitoring.aspx"
                 onclick="document.getElementById('ifrmDetail').src='/Finance/Duty/Exports/DutyEMSAnalysisExport.aspx';return false">Analysis</a></li>
          <li><a id="Header_ctl06_m0_m1_m1" href="/Monitoring/Monitoring.aspx">Log</a></li>
        </ul></li>
    </ul></li>
  <li><a id="Header_ctl06_m1" href="/Monitoring/Monitoring.aspx">Employee</a></li>
</ul>
<iframe id="ifrmDetail" style="width:900px;height:400px"></iframe>
</body></html>
