"""Key Contacts: find the client in Care Planning, then fill and save their Key Contacts Form."""
from .. import settings
from ..cp.case import CaseAmbiguous, GroupPageUnknown, case_id_from_url, find_case
from ..cp.checklist import initials
from ..cp.formfill import FormProblems
from ..cp.key_contacts import Contact, SeveralForms, save_key_contacts
from ..evo.netlock import blocked
from ..evo.session import close_session, open_care_planning, open_session, wait_for_signin
from ..jobs import UserFacingError

TASK = "key-contacts"
PURPOSE = "Fill and save the client's Key Contacts Form in Care Planning"
FIELDS = ("section", "name", "type", "details", "emergency")


def to_contacts(rows: list[dict]) -> list[Contact]:
    out = []
    for r in rows or []:
        c = Contact(**{k: r.get(k) for k in FIELDS if r.get(k) is not None})
        c.emergency = bool(c.emergency) and c.section == "nok"
        out.append(c)
    return out


def run(run, client: str, case_url: str, contacts: list[dict]) -> dict:
    st = settings.load_settings()
    who = initials(client)
    people = to_contacts(contacts)
    run.progress("Opening Access in a separate window. Sign in there, then leave that window open: this app closes it when it's done. If nothing happens after you sign in, click \"I've signed in\".")
    ctx = open_session(headless=False)
    run.live_blocked = getattr(ctx, "_lca_blocked", None)
    try:
        wait_for_signin(ctx, timeout_s=st["signin_timeout_s"], confirmed=run.signed_in_event, progress=run.progress)
        run.progress("Signed in. Opening Care Planning...")
        open_care_planning(ctx)
        page = ctx.new_page()
        run.note_read("client names")
        case_id = case_id_from_url(case_url or "")
        if not case_id:
            run.progress(f"Finding {who} in Care Planning...")
            try:
                case_id = find_case(page, client)
            except CaseAmbiguous as e:
                raise UserFacingError(f"{e.count} clients match that name in Care Planning. Type the full name, "
                                      "or paste the client's Care Planning address.") from None
        run.progress(f"Filling the Key Contacts Form for {who} ({len(people)} people)...")
        run.note_read("contacts")
        try:
            res = save_key_contacts(page, case_id, people)
        except SeveralForms as e:
            raise UserFacingError(f"This client has {e.count} Key Contacts forms in Care Planning, so nothing was "
                                  "saved: the app can't tell which one is current. Please check them in Care Planning.") from None
        except GroupPageUnknown:
            raise UserFacingError("Care Planning's Key Contacts page didn't look as expected, so the app couldn't tell "
                                  "whether the client already has a form. Nothing was saved. Please run Check "
                                  "connection and send the result to Claude.") from None
        except FormProblems as e:
            raise UserFacingError("Care Planning's Key Contacts form did not match what the app expects, so nothing "
                                  f"was saved ({'; '.join(e.problems)}). Please run Check connection and send the "
                                  "result to Claude.") from None
        if res.added:
            run.note_saved(f"Key Contacts Form saved in Care Planning ({res.added} added)")
        run.progress(f"Done: {res.added} added, {res.already_there} already on the form"
                     + (" (existing form edited)." if res.edited_existing else "."))
        return {"client": who, "added": res.added, "already_there": res.already_there,
                "edited_existing": res.edited_existing}
    finally:
        run.blocked_hosts = blocked(ctx)
        close_session(ctx)
