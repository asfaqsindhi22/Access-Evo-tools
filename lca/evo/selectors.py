"""Every URL, menu label and form control name used to drive Access, in one place.

Taken from Ash's skill notes (access-evo-navigation, visit-time-tracker). Items
marked GUESS are not in the notes; the "Check connection" probe reports the real
structure (never values) so they can be corrected here and nowhere else.
"""
import os

# Hosts
def start_url() -> str:
    return os.environ.get("LCA_EVO_BASE", "https://go.accessacloud.com")


def cp_url() -> str:
    return os.environ.get("LCA_CP_BASE", "https://cloud6.mobizio.com")


ALLOWED_HOST_SUFFIXES = (".accessacloud.com", "accessacloud.com", "cloud6.mobizio.com")

# Each EMS control posts back, so wait after setting each one (skill: about 3 seconds).
def postback_wait() -> float:
    return float(os.environ.get("LCA_POSTBACK_WAIT", "3"))


# Signed in = the Access Button (app launcher, top left) is visible. CONFIRMED by probe 09/12/2026.
LAUNCHER = "button.access-button-header, button[aria-label='Access Button']"
MENU_PRODUCTS = "Products"          # GUESS: clicked only if present
PEOPLE_PLANNER = "People Planner"   # GUESS: menu item text
PP_OPEN_TIMEOUT_S = 60             # includes People Planner's own sign-in hop through identity.accessacloud.com
PP_DIRECT_READY_MS = 20000         # saved address: People Planner's menu must show within 20 s
MENU_CLICK_TIMEOUT_MS = 10000       # a wrong guess fails in 10 s, not the 30 s default
MENU_STEP_MS = 2000                 # each menu step is short, so a pop-up costs ~2 s, not a full timeout
SIGNIN_RECHECK_S = 20               # after a failed step: how long the reloaded dashboard may take
# Frames on the Access page that are never People Planner itself (seen in the probe, 10/12/2026)
NOT_PRODUCT_FRAMES = ("button-app.", "/identity/", "identity.accessacloud.com", "sessioniframe", "checksession")
MENU_TOTAL_S = 20                   # give up on the menu route after this

# People Planner: Monitoring > Visit (hover) > EMS > Analysis
# People Planner route to EMS Analysis, CONFIRMED by the Claude in Chrome map (10/12/2026):
# the "Monitoring" top tab navigates on CLICK to /Monitoring/Monitoring.aspx; in its second row
# Visit and EMS open on HOVER, and Analysis is CLICKED. The form then loads in iframe #ifrmDetail.
EMS_MENU_PATH = ["Monitoring", "Visit", "EMS"]   # labels (first one also marks People Planner as ready)
PP_MONITORING_PATH = "/Monitoring/Monitoring.aspx"
PP_TAB_MONITORING = "[id^='Header_RadTabStrip1'] >> text=Monitoring"
PP_MENU_HOVER = ["#Header_ctl06_m0", "#Header_ctl06_m0_m1"]          # Visit, EMS
PP_MENU_ANALYSIS = "#Header_ctl06_m0_m1_m0"                          # Analysis
EMS_ITEM = "Analysis"
EMS_FRAME_MARK = "DutyEMSAnalysisExport"
EMS_DIRECT_PATH = "/Finance/Duty/Exports/DutyEMSAnalysisExport.aspx"  # backup: the form's own page

# (label, selector, fixed value or None). Order matters: each change posts the form back.
# CONFIRMED ids (10/12/2026). Branch options: All, Warwickshire Branch, WCC/SL, Coventry Branch.
EMS_CONTROLS = [
    ("Type", "#ddlType", "Detail"),
    ("Branch", "#ddlBranch", None),
    ("Area", "#ddlBranchArea", "All"),
    ("By", "#ddlBy", "Customer"),
    ("Start", "#txtDateStart", None),
    ("End", "#txtDateEnd", None),
]
EMS_EXPORT = "#btnExport, input[name$='btnExport']"
EMS_BRANCHES = ["All except Preston", "Warwickshire Branch", "WCC/SL", "Coventry Branch"]
DATE_FORMAT = "%d/%m/%Y"
DEFAULT_BRANCH = "All except Preston"  # Access has no Preston branch: "All" is chosen and the tracker leaves Preston out

# Pop-ups Access shows over the page after sign-in, e.g. "Set up your MyEvo" (seen 10/12/2026).
# Only "decline / close" buttons are ever clicked, never "Add ..." or "Accept".
POPUP_DIALOG = "[role=dialog], [aria-modal=true], .modal.show, .cdk-overlay-pane"
POPUP_DISMISS_TEXTS = ["Skip for now", "Not now", "Maybe later", "No thanks", "Skip", "Dismiss", "Got it", "Close"]
POPUP_CLOSE_CSS = "[aria-label='Close' i], [aria-label='Dismiss' i], button.close, button.btn-close"


def pp_mark() -> str:
    """Text in People Planner's own address, once it has finished signing in (probe 10/12/2026)."""
    return os.environ.get("LCA_PP_MARK", "peopleplanner.biz")


CARE_PLANNING = "Care Planning"     # menu item (confirmed in the probe's menu list, 10/12/2026)
CP_DIRECT_GRACE_S = 15              # Care Planning's own address: if not signed in by then, use the menu
