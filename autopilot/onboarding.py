"""Robin's onboarding, as designed in Figma ("Robin – Onboarding design", approved 6 Dec 2026).

All of it happens before sign-in, in six steps with a tappable stepper:

  1 About you     name, birthday (day and month), age range, phone, email, wake, sleep,
                  morning brief time. The phone type is detected by the app, never asked.
  2 What you do   search any job (accountant, fish farmer, CTO...) or add your own; every
                  job gets follow-up questions; then what they look after outside work.
  3 Automate      one merged list built from steps 1 and 2: "What would you like to automate?"
  4 Details       Robin sorts the picks into categories itself and asks only what each needs.
  5 Goal          one goal with its own category, a date and how often to check in.
  6 Tools         what they already use; connecting happens after sign-in and plan choice.

Then Robin's analysis greets them, sums up what it heard, suggests Free, Pro or Max, and
the person chooses. Free goes to sign-in then the dashboard; Pro and Max go to sign-in,
then Paystack, then the dashboard.

Answers become tags (job:accountant, group:founder, life:pets, fu:team_size:solo,
tool:gmail, phone:ios), tags pick the automations, and each automation's capabilities
map to the named tool that fits the person. The server enforces the plan: picks beyond
the plan's limit wait as "needs_plan" until the person moves up.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from .billing import DRAFT_NOTE, PLAN_INFO
from .entitlements import PLANS, LimitReached, Plan
from .gate import utcnow

CURRENT_PHASE = 1   # Phase 1: Core spine. Automations from later phases aren't live yet.
PHASES = {2: "Phase 2 (weeks 7 to 12)", 3: "Phase 3 (weeks 13 to 18)", 4: "Phase 4 (weeks 19 to 26)"}


# ---- building blocks --------------------------------------------------------
def opt(id: str, label: str, **extra: str) -> dict[str, str]:
    return {"id": id, "label": label, **extra}


def q(id: str, step: int, label: str, kind: str, options: list[dict[str, str]] | None = None, *,
      other: bool = False, help: str = "", placeholder: str = "", show_if: dict[str, list[str]] | None = None,
      required: bool = False, card: str = "") -> dict[str, Any]:
    """kind: text, email, phone, birthday (MM-DD), date (YYYY-MM-DD), single (chips), multi (chips),
    dropdown (one choice from a list), search (many from a long searchable list, plus your own)."""
    out: dict[str, Any] = {"id": id, "step": step, "label": label, "type": kind, "other": other,
                           "required": required}
    if options is not None:
        out["options"] = options
    if help:
        out["help"] = help
    if placeholder:
        out["placeholder"] = placeholder
    if show_if:
        out["show_if"] = show_if   # any one of these picked; "job_group" means a group of a picked job
    if card:
        out["card"] = card         # follow-ups that share a card title are shown together
    return out


def _hour(h: int, m: int = 0) -> str:
    return f"{(h - 1) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}"


TIMES = [opt(f"{h:02d}:{m:02d}", _hour(h, m)) for h in range(4, 24) for m in (0, 30)]
YES_NO = [opt("yes", "Yes"), opt("no", "No")]
WEEKDAYS = [opt(d.lower()[:3], d) for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
                                             "Sunday")]

# ---- step 2: jobs -------------------------------------------------------------
# id, label, group. The app searches this list; anything not here can be added as their own.
JOBS: list[dict[str, str]] = [opt(i, l, group=g) for i, l, g in (
    ("founder", "Founder", "founder"), ("business_owner", "Business owner", "founder"),
    ("ceo", "CEO or managing director", "founder"), ("startup_founder", "Startup founder", "founder"),
    ("accountant", "Accountant", "accountant"), ("chartered_accountant", "Chartered accountant", "accountant"),
    ("bookkeeper", "Bookkeeper", "accountant"), ("auditor", "Auditor", "accountant"),
    ("tax_consultant", "Tax consultant", "accountant"), ("accounts_officer", "Accounts officer", "accountant"),
    ("fish_farmer", "Fish farmer", "farmer"), ("poultry_farmer", "Poultry farmer", "farmer"),
    ("crop_farmer", "Crop farmer", "farmer"), ("livestock_farmer", "Livestock farmer", "farmer"),
    ("agripreneur", "Agripreneur", "farmer"),
    ("executive_assistant", "Executive assistant", "assistant"), ("virtual_assistant", "Virtual assistant", "assistant"),
    ("personal_assistant", "Personal assistant", "assistant"), ("secretary", "Secretary", "assistant"),
    ("office_manager", "Office manager", "assistant"),
    ("cto", "CTO", "tech"), ("software_developer", "Software developer", "tech"),
    ("engineering_manager", "Engineering manager", "tech"), ("product_manager", "Product manager", "tech"),
    ("product_designer", "Product designer", "tech"), ("data_analyst", "Data analyst", "tech"),
    ("it_support", "IT support", "tech"),
    ("employee", "Employee", "office"), ("manager", "Manager", "office"), ("civil_servant", "Civil servant", "office"),
    ("banker", "Banker", "office"), ("lawyer", "Lawyer", "office"), ("hr", "HR officer", "office"),
    ("marketer", "Marketer", "office"), ("sales", "Sales rep", "office"), ("consultant", "Consultant", "office"),
    ("real_estate", "Real estate agent", "office"), ("project_manager", "Project manager", "office"),
    ("account_manager", "Account manager", "office"), ("customer_service", "Customer service", "office"),
    ("doctor", "Doctor", "health_worker"), ("nurse", "Nurse", "health_worker"),
    ("pharmacist", "Pharmacist", "health_worker"), ("lab_scientist", "Lab scientist", "health_worker"),
    ("midwife", "Midwife", "health_worker"), ("community_health", "Community health worker", "health_worker"),
    ("teacher", "Teacher", "teacher"), ("lecturer", "Lecturer", "teacher"), ("tutor", "Private tutor", "teacher"),
    ("trader", "Trader", "shop"), ("shop_owner", "Shop owner", "shop"), ("market_trader", "Market trader", "shop"),
    ("online_vendor", "Online vendor", "shop"), ("pharmacy_owner", "Pharmacy owner", "shop"),
    ("supermarket_owner", "Supermarket owner", "shop"),
    ("freelancer", "Freelancer", "freelancer"), ("writer", "Writer", "freelancer"),
    ("graphic_designer", "Graphic designer", "freelancer"), ("translator", "Translator", "freelancer"),
    ("content_creator", "Content creator", "creator"), ("influencer", "Influencer", "creator"),
    ("musician", "Musician", "creator"), ("photographer", "Photographer", "artisan"),
    ("fashion_designer", "Fashion designer or tailor", "artisan"), ("hairdresser", "Hairdresser or barber", "artisan"),
    ("makeup_artist", "Makeup artist", "artisan"), ("caterer", "Caterer", "artisan"), ("baker", "Baker", "artisan"),
    ("event_planner", "Event planner", "artisan"), ("mechanic", "Mechanic", "artisan"),
    ("electrician", "Electrician", "artisan"), ("plumber", "Plumber", "artisan"),
    ("driver", "Driver", "driver"), ("dispatch_rider", "Dispatch rider", "driver"),
    ("logistics", "Logistics operator", "driver"),
    ("student", "Student", "student"), ("corper", "NYSC corps member", "student"),
    ("job_seeker", "Looking for work", "job_seeker"),
)]
JOB_BY_ID = {j["id"]: j for j in JOBS}
POPULAR_JOBS = ["founder", "accountant", "fish_farmer", "executive_assistant", "cto", "teacher", "nurse", "trader",
                "software_developer", "student", "freelancer"]
GROUP_NOUN = {  # "Because you're ..." when we only know the group
    "founder": "running a business", "accountant": "an accountant", "farmer": "a farmer",
    "assistant": "an assistant", "tech": "in tech", "office": "working in an office", "health_worker": "a health worker",
    "teacher": "a teacher", "shop": "a trader", "freelancer": "a freelancer", "creator": "a creator",
    "artisan": "running a service business", "driver": "on the road for work", "student": "a student",
    "job_seeker": "looking for work", "custom": "busy at work",
}

LIFE = [opt("kids", "Kids"), opt("pets", "Pets"), opt("fitness", "Fitness"), opt("rent_bills", "Rent and bills"),
        opt("elderly_parent", "An elderly parent"), opt("studies", "Studies"), opt("faith", "Faith"),
        opt("side_hustle", "Side hustle")]
LIFE_REASON = {"kids": "you look after kids", "pets": "you have pets", "fitness": "you look after your fitness",
               "rent_bills": "you pay rent and bills", "elderly_parent": "you look after a parent",
               "studies": "you're studying", "faith": "your faith matters to you",
               "side_hustle": "you have a side hustle"}

TOOL_GROUPS = {
    "email": ("Email", [opt("gmail", "Gmail"), opt("outlook_mail", "Outlook"), opt("yahoo", "Yahoo Mail")]),
    "calendar": ("Calendar", [opt("google_calendar", "Google Calendar"), opt("outlook_calendar", "Outlook calendar"),
                              opt("phone_calendar", "My phone's calendar")]),
    "messages": ("Messages", [opt("whatsapp_personal", "WhatsApp"), opt("whatsapp_business", "WhatsApp Business"),
                              opt("sms", "SMS"), opt("telegram", "Telegram"), opt("slack", "Slack"),
                              opt("teams", "Microsoft Teams")]),
    "notes": ("Notes and tasks", [opt("notion", "Notion"), opt("google_docs", "Google Docs or Drive"),
                                  opt("spreadsheets", "Spreadsheets"), opt("notes", "A notes app"),
                                  opt("trello", "Trello"), opt("github", "GitHub")]),
}
TOOL_LABEL = {o["id"]: o["label"] for _, opts in TOOL_GROUPS.values() for o in opts}

CATEGORY_LABEL = {"work": "Work", "business": "Business", "money": "Money", "home": "Home", "health": "Health",
                  "learning": "Learning", "faith": "Faith", "farm": "Farm", "personal": "Personal"}
GOAL_CATEGORIES = [opt(k, v) for k, v in CATEGORY_LABEL.items() if k != "farm"] + [opt("other", "Other")]

STEPS = [
    {"step": 1, "title": "About you", "purpose": "So Robin knows who it's helping and when you're up."},
    {"step": 2, "title": "What you do", "purpose": "Your work and what you look after outside it."},
    {"step": 3, "title": "Automate", "purpose": "One list, built from your answers."},
    {"step": 4, "title": "Details", "purpose": "Robin sorts your picks and asks only what it needs."},
    {"step": 5, "title": "Goal", "purpose": "One thing you want to make happen."},
    {"step": 6, "title": "Tools", "purpose": "What you already use. You connect them after you sign in."},
]


def questions() -> dict[str, Any]:
    """Steps 1, 2, 5 and 6. Step 3 comes from /onboarding/automate and step 4 from each pick's details."""
    G = lambda *g: {"job_group": list(g)}  # noqa: E731
    qs = [
        # Step 1: About you
        q("name", 1, "Your name", "text", placeholder="What should Robin call you?", required=True),
        q("birthday", 1, "Birthday", "birthday", help="Day and month only, so Robin can wish you well."),
        q("age_range", 1, "Age range", "dropdown", [opt("under_18", "Under 18"), opt("18_24", "18 to 24"),
                                                    opt("25_34", "25 to 34"), opt("35_44", "35 to 44"),
                                                    opt("45_54", "45 to 54"), opt("55_plus", "55 or older")]),
        q("phone_number", 1, "Phone number", "phone", placeholder="0803 123 4567"),
        q("email", 1, "Email", "email", placeholder="you@example.com", help="For receipts and anything you ask "
                                                                            "Robin to send there."),
        q("wake", 1, "I wake up at", "dropdown", TIMES),
        q("sleep", 1, "I sleep at", "dropdown", TIMES),
        q("brief_time", 1, "Morning brief at", "dropdown", TIMES, help="Robin plans your day and sends it then."),
        # Step 2: What you do
        q("jobs", 2, "What do you do?", "search", JOBS, other=True, required=True,
          placeholder="Search: accountant, fish farmer, CTO…", help="Pick more than one if you wear many hats."),
        # Every job group gets follow-ups.
        q("founder_codes", 2, "Do you write code?", "single", YES_NO, show_if=G("founder"),
          card="About your business"),
        q("team_size", 2, "How big is your team?", "single",
          [opt("solo", "Just me"), opt("2_10", "2 to 10"), opt("11_50", "11 to 50"), opt("50_plus", "More than 50")],
          show_if=G("founder", "office", "tech"), card="About your team"),
        q("acct_clients", 2, "Who do you keep accounts for?", "multi",
          [opt("individuals", "Individuals"), opt("small_business", "Small businesses"),
           opt("companies", "Big companies"), opt("own_company", "My own company")], show_if=G("accountant"),
          card="About your accounting work"),
        q("acct_busy", 2, "When are you busiest?", "multi",
          [opt("month_end", "Month-end"), opt("tax_season", "Tax season"), opt("year_end", "Year-end audit")],
          show_if=G("accountant"), card="About your accounting work"),
        q("farm_what", 2, "What do you farm?", "multi",
          [opt("fish", "Fish"), opt("poultry", "Poultry"), opt("crops", "Crops"), opt("livestock", "Livestock")],
          other=True, show_if=G("farmer"), card="About your farm"),
        q("farm_sells", 2, "Do you sell straight to buyers?", "single", YES_NO, show_if=G("farmer"),
          card="About your farm"),
        q("assist_who", 2, "How many people do you support?", "single",
          [opt("one", "One person"), opt("few", "2 or 3"), opt("team", "A whole team")], show_if=G("assistant"),
          card="About who you support"),
        q("assist_what", 2, "What do you handle for them?", "multi",
          [opt("calendar", "Calendar"), opt("email", "Email"), opt("travel", "Travel"), opt("meetings", "Meetings"),
           opt("expenses", "Expenses")], show_if=G("assistant"), card="About who you support"),
        q("tech_github", 2, "Does your team use GitHub?", "single", YES_NO, show_if=G("tech"),
          card="About your tech work"),
        q("tech_lead", 2, "Do you lead other people?", "single", YES_NO, show_if=G("tech"),
          card="About your tech work"),
        q("office_day", 2, "What fills your work day?", "multi",
          [opt("meetings", "Meetings"), opt("emails", "Emails"), opt("reports", "Reports"), opt("calls", "Calls"),
           opt("chasing", "Chasing people")], show_if=G("office", "custom"), card="About your work day"),
        q("health_shifts", 2, "What are your shifts like?", "single",
          [opt("day", "Day shifts"), opt("night", "Night shifts"), opt("rotating", "Rotating"),
           opt("on_call", "On call")], show_if=G("health_worker"), card="About your shifts"),
        q("teach_level", 2, "Who do you teach?", "multi",
          [opt("primary", "Primary"), opt("secondary", "Secondary"), opt("university", "University"),
           opt("private", "Private lessons")], show_if=G("teacher"), card="About your teaching"),
        q("shop_sells", 2, "What do you sell?", "multi",
          [opt("food", "Food and drinks"), opt("provisions", "Provisions"), opt("clothing", "Clothing"),
           opt("electronics", "Phones and electronics"), opt("beauty", "Beauty"), opt("pharmacy", "Medicines")],
          other=True, show_if=G("shop"), card="About your shop"),
        q("shop_expires", 2, "Do any of your items expire?", "single", YES_NO, show_if=G("shop"),
          card="About your shop"),
        q("freelance_pay", 2, "How do clients pay you?", "single",
          [opt("project", "Per project"), opt("retainer", "Monthly retainer"), opt("hourly", "By the hour")],
          show_if=G("freelancer"), card="About your clients"),
        q("freelance_invoices", 2, "Do you send invoices?", "single", YES_NO, show_if=G("freelancer"),
          card="About your clients"),
        q("creator_where", 2, "Where do you post?", "multi",
          [opt("instagram", "Instagram"), opt("tiktok", "TikTok"), opt("youtube", "YouTube"), opt("x", "X"),
           opt("linkedin", "LinkedIn")], other=True, show_if=G("creator"), card="About your content"),
        q("artisan_bookings", 2, "How do customers book you?", "multi",
          [opt("whatsapp", "WhatsApp"), opt("calls", "Calls"), opt("walk_in", "Walk-ins"),
           opt("instagram", "Instagram")], show_if=G("artisan"), card="About your customers"),
        q("driver_jobs", 2, "How do you get jobs?", "multi",
          [opt("apps", "Ride or delivery apps"), opt("regulars", "Regular customers"), opt("whatsapp", "WhatsApp")],
          show_if=G("driver"), card="About your work"),
        q("study_level", 2, "What are you studying for?", "single",
          [opt("secondary", "Secondary school"), opt("university", "University"),
           opt("professional", "A professional exam")], show_if=G("student"), card="About your studies"),
        q("seeking", 2, "What kind of work are you looking for?", "multi",
          [opt("full_time", "Full time"), opt("part_time", "Part time"), opt("remote", "Remote"),
           opt("contract", "Contract")], show_if=G("job_seeker"), card="About your search"),
        q("life", 2, "Outside work, what do you look after?", "multi", LIFE, other=True),
        q("pets", 2, "Which pets?", "multi", [opt("dog", "Dog"), opt("cat", "Cat"), opt("bird", "Bird"),
                                              opt("fish", "Fish")], other=True, show_if={"life": ["pets"]},
          card="About your pets"),
        q("kids_age", 2, "How old are they?", "multi",
          [opt("under_5", "Under 5"), opt("primary", "Primary school"), opt("secondary", "Secondary school"),
           opt("older", "Older")], show_if={"life": ["kids"]}, card="About your kids"),
        # Step 5: Goal
        q("goal", 5, "What do you want to achieve?", "text", placeholder="Get my first 100 customers"),
        q("goal_category", 5, "Which part of life is this?", "single", GOAL_CATEGORIES),
        q("goal_deadline", 5, "By when", "date"),
        q("goal_check_in", 5, "Check in with me", "dropdown",
          [opt("daily", "Every day"), opt("monday", "Every Monday"), opt("friday", "Every Friday"),
           opt("fortnightly", "Every two weeks")]),
        # Step 6: Tools
        *[q(f"tools_{k}", 6, label, "multi", opts, other=True) for k, (label, opts) in TOOL_GROUPS.items()],
    ]
    return {"steps": STEPS, "questions": qs, "popular_jobs": POPULAR_JOBS,
            "categories": CATEGORY_LABEL, "plans": PLAN_INFO, "plans_note": DRAFT_NOTE}


# ---- answers -> tags ----------------------------------------------------------
def _ids(answers: dict[str, Any], key: str) -> list[str]:
    v = answers.get(key) or {}
    if isinstance(v, dict):
        return list(v.get("picked") or [])
    return list(v) if isinstance(v, list) else [v]


def _value(answers: dict[str, Any], key: str) -> str:
    v = answers.get(key) or {}
    return str(v.get("value") or "").strip() if isinstance(v, dict) else str(v).strip()


def job_groups(answers: dict[str, Any]) -> list[str]:
    groups = [JOB_BY_ID[j]["group"] for j in _ids(answers, "jobs") if j in JOB_BY_ID]
    if (answers.get("jobs") or {}).get("custom"):
        groups.append("custom")
    return list(dict.fromkeys(groups))


def visible(question: dict[str, Any], answers: dict[str, Any]) -> bool:
    cond = question.get("show_if")
    if not cond:
        return True
    for key, wanted in cond.items():
        have = job_groups(answers) if key == "job_group" else _ids(answers, key)
        if set(have) & set(wanted):
            return True
    return False


def tags_for(answers: dict[str, Any]) -> set[str]:
    tags = {f"job:{j}" for j in _ids(answers, "jobs")}
    tags |= {f"group:{g}" for g in job_groups(answers)}
    tags |= {f"life:{x}" for x in _ids(answers, "life")}
    for qq in questions()["questions"]:
        if qq["step"] == 2 and qq["id"] not in ("jobs", "life") and visible(qq, answers):
            tags |= {f"fu:{qq['id']}:{x}" for x in _ids(answers, qq["id"])}
    for k in TOOL_GROUPS:
        tags |= {f"tool:{t}" for t in _ids(answers, f"tools_{k}")}
    device = _value(answers, "device")
    if device in ("ios", "android"):
        tags.add(f"phone:{device}")
    return tags


def _reason(tag: str, answers: dict[str, Any]) -> str:
    kind, _, rest = tag.partition(":")
    if kind == "job" and rest in JOB_BY_ID:
        label = JOB_BY_ID[rest]["label"]
        return f"Because you're {'an' if label[0].lower() in 'aeiou' else 'a'} {label.lower()}"
    if kind == "group":
        if rest == "founder":
            return "Because you run a business"
        mine = [JOB_BY_ID[j]["label"] for j in _ids(answers, "jobs") if JOB_BY_ID.get(j, {}).get("group") == rest]
        if mine:
            label = mine[0]
            return f"Because you're {'an' if label[0].lower() in 'aeiou' else 'a'} {label.lower()}"
        return f"Because you're {GROUP_NOUN.get(rest, 'busy at work')}"
    if kind == "life":
        return f"Because {LIFE_REASON.get(rest, 'of what you look after')}"
    if kind == "tool":
        return f"Because you use {TOOL_LABEL.get(rest, rest)}"
    if kind == "fu":
        return "From what you told me about your work"
    return "Something many people find useful"


# ---- tools: capability -> named tool for this person ------------------------
@dataclass(frozen=True)
class NamedTool:
    name: str
    when: tuple[str, ...] = ()      # any of these tags; empty means always fits
    note: str = ""


CAPABILITIES: dict[str, tuple[NamedTool, ...]] = {
    "model": (NamedTool("Claude Haiku 5.5"),),
    "memory": (NamedTool("Robin memory (built in)"),),
    "reminders": (NamedTool("Robin reminders (built in)"),),
    "scheduler": (NamedTool("Robin scheduler (built in)"),),
    "tasks": (NamedTool("Robin tasks and goals (built in)"),),
    "reports": (NamedTool("Robin reports (built in)"),),
    "stock": (NamedTool("Robin stock tracker (built in)"),),
    "files": (NamedTool("Files you upload"),),
    "calendar": (NamedTool("Google Calendar", ("tool:google_calendar", "tool:gmail")),
                 NamedTool("Outlook calendar (Microsoft Graph)", ("tool:outlook_calendar", "tool:outlook_mail")),
                 NamedTool("Your phone's calendar")),
    "email": (NamedTool("Gmail", ("tool:gmail",)), NamedTool("Outlook mail (Microsoft Graph)", ("tool:outlook_mail",)),
              NamedTool("Yahoo Mail", ("tool:yahoo",))),
    "messaging": (NamedTool("Gmail", ("tool:gmail",)), NamedTool("Outlook mail (Microsoft Graph)", ("tool:outlook_mail",)),
                  NamedTool("Slack", ("tool:slack",)), NamedTool("WhatsApp Business", ("tool:whatsapp_business",)),
                  NamedTool("Share or paste messages to me", (),
                            "Personal WhatsApp can't be read, so you share or paste messages in.")),
    "whatsapp_business": (NamedTool("WhatsApp Business Platform", ("tool:whatsapp_business",)),),
    "contacts": (NamedTool("Google Contacts", ("tool:gmail", "tool:google_calendar")),
                 NamedTool("Your phone's contacts")),
    "web_search": (NamedTool("Brave Search (Exa as backup)"),),
    "page_fetch": (NamedTool("Page fetcher"),),
    "github": (NamedTool("GitHub (read only)", ("tool:github",)),),
    "push": (NamedTool("Apple push notifications", ("phone:ios",)), NamedTool("Android push notifications")),
}


def pick_tool(capability: str, tags: set[str]) -> NamedTool | None:
    for tool in CAPABILITIES[capability]:
        if not tool.when or tags & set(tool.when):
            return tool
    return None


# ---- automations ---------------------------------------------------------------
Acts = Literal["asks", "runs", "reminds", "reads"]
ACTS_TEXT = {"asks": "Asks you first", "runs": "Runs on its own, only for you",
             "reminds": "Only reminds you", "reads": "Only reads, never sends"}


def field(id: str, label: str, kind: str, options: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """A step 4 detail: dropdown, multi (chips), date or text."""
    out: dict[str, Any] = {"id": id, "label": label, "type": kind}
    if options is not None:
        out["options"] = options
    return out


DAY = field("day", "Which day?", "dropdown", WEEKDAYS + [opt("daily", "Every day")])
TIME = field("time", "What time?", "dropdown", TIMES)
WHOSE = field("whose", "Whose messages?", "multi", [opt("clients", "Clients"), opt("customers", "Customers"),
                                                     opt("team", "My team"), opt("investors", "Investors"),
                                                     opt("everyone", "Everyone")])
WAIT = field("after", "Follow up after", "dropdown", [opt("1d", "1 day"), opt("2d", "2 days"), opt("3d", "3 days"),
                                                      opt("1w", "A week")])
BEFORE = [opt("1d", "1 day before"), opt("3d", "3 days before"), opt("5d", "5 days before"), opt("1w", "A week before")]


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    kind: Literal["repetitive", "scheduled"]
    category: str                           # a key of CATEGORY_LABEL; Robin's own sorting in step 4
    suggested_for: tuple[str, ...]          # tags: job:x, group:x, life:x, fu:q:x, tool:x
    needs: tuple[str, ...]                  # required capabilities
    acts: Acts
    phase: int
    optional: tuple[str, ...] = ()
    plan: Literal["free", "pro", "max"] = "free"   # the lowest plan that includes it
    details: tuple[dict[str, Any], ...] = ()
    reaches_others: bool = False
    brief: str = ""                         # line in the morning brief preview
    try_it: str = ""                        # a sample request for "try this now" (asks-first automations)


T = Template
CATALOG: tuple[Template, ...] = (
    # Work and business
    T("draft_replies", "Reply to routine messages and emails", "repetitive", "work",
      ("group:founder", "group:assistant", "group:freelancer", "group:artisan", "fu:office_day:emails",
       "fu:assist_what:email", "tool:gmail", "tool:outlook_mail"), ("messaging", "memory", "model"), "asks", 2,
      details=(WHOSE,), brief="Replies drafted for messages you haven't answered, waiting for your yes.",
      try_it="Reply to a client who asked when the project will be ready, and say we're on track for Friday."),
    T("follow_up", "Follow up when someone goes quiet", "repetitive", "work",
      ("group:founder", "group:freelancer", "job:sales", "job:account_manager", "job:real_estate",
       "fu:office_day:chasing", "group:job_seeker"), ("memory", "messaging", "model"), "asks", 2,
      details=(WAIT, WHOSE), brief="Follow-ups proposed for people who've gone quiet.",
      try_it="Follow up with a client who hasn't replied to my proposal in 2 days."),
    T("chase_invoices", "Chase unpaid invoices", "repetitive", "money",
      ("group:founder", "group:freelancer", "group:accountant", "group:artisan", "fu:freelance_invoices:yes",
       "life:side_hustle"), ("messaging", "memory", "model"), "asks", 2,
      details=(field("chase_after", "Chase after", "dropdown", [opt("3d", "3 days late"), opt("7d", "7 days late"),
                                                                 opt("14d", "14 days late")]),
               field("how", "How", "dropdown", [opt("email", "Polite email"), opt("whatsapp", "WhatsApp message")])),
      brief="Invoices that are overdue, with a polite reminder drafted for your yes.",
      try_it="Remind a client politely that invoice 104 for ₦250,000 is 7 days overdue."),
    T("month_end", "Month-end reminders for each client", "repetitive", "work",
      ("group:accountant", "fu:acct_busy:month_end"), ("reminders", "tasks"), "reminds", 2,
      details=(field("remind", "Remind me", "dropdown", [opt("1d", "1 day before month-end"),
                                                          opt("3d", "3 days before month-end"),
                                                          opt("1w", "A week before month-end")]),),
      brief="Clients whose month-end work is due soon."),
    T("tax_deadlines", "Tax and filing deadline reminders", "repetitive", "money",
      ("group:accountant", "fu:acct_busy:tax_season", "group:founder", "group:freelancer"),
      ("reminders", "calendar"), "reminds", 2,
      details=(field("which", "Which ones?", "multi", [opt("vat", "VAT"), opt("paye", "PAYE"),
                                                         opt("cit", "Company income tax"),
                                                         opt("annual_returns", "Annual returns")]),),
      brief="Tax and filing deadlines coming up."),
    T("meeting_prep", "Meeting prep before each event", "repetitive", "work",
      ("fu:office_day:meetings", "fu:assist_what:meetings", "group:founder"), ("calendar", "memory"), "reads", 2,
      optional=("web_search",),
      details=(field("how_early", "How long before?", "dropdown",
                     [opt("15m", "15 minutes"), opt("1h", "1 hour"), opt("morning", "In the morning brief")]),),
      brief="Notes for today's meetings."),
    T("manage_calendar", "Keep someone's calendar and meetings in order", "repetitive", "work",
      ("group:assistant", "fu:assist_what:calendar"), ("calendar", "messaging"), "asks", 2,
      brief="Today's calendar for the people you support, with clashes to fix.",
      try_it="Move my boss's 3 PM call to tomorrow morning and let the other person know."),
    T("weekly_plan", "Plan my week every Sunday night", "scheduled", "work",
      ("group:founder", "group:assistant", "group:freelancer", "group:office", "group:tech"),
      ("calendar", "tasks", "reminders"), "runs", 2,
      details=(field("day", "Which day?", "dropdown", WEEKDAYS), TIME), brief="Your plan for the week ahead."),
    T("focus_blocks", "Plan my focus blocks for tomorrow", "repetitive", "work",
      ("group:tech", "fu:founder_codes:yes"), ("calendar",), "asks", 2,
      brief="Focus blocks for today, added after your yes.", try_it="Plan two focus blocks for tomorrow morning."),
    T("inbox_sort", "Sort my inbox by urgency each morning", "repetitive", "work",
      ("fu:office_day:emails", "fu:assist_what:email"), ("email",), "reads", 2,
      brief="Your inbox, sorted by what's urgent."),
    T("github_standup", "Daily stand-up summary from GitHub", "scheduled", "work",
      ("fu:tech_github:yes", "fu:founder_codes:yes", "tool:github"), ("github", "model"), "runs", 2,
      details=(TIME,), brief="Yesterday's commits and pull requests, summarised."),
    T("pr_nudge", "Nudge me when a pull request waits over a day", "repetitive", "work",
      ("fu:tech_github:yes", "fu:tech_lead:yes"), ("github",), "reminds", 2, brief="Pull requests waiting on you."),
    T("notes_to_actions", "Turn meeting notes into action items", "repetitive", "work",
      ("fu:office_day:meetings", "fu:assist_what:meetings", "fu:tech_lead:yes"), ("files", "tasks", "model"),
      "reads", 2, brief="Action items from your last meeting."),
    T("report_drafts", "Draft my weekly report", "scheduled", "work", ("fu:office_day:reports",),
      ("memory", "model", "reports"), "asks", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),),
      brief="This week's report, drafted for you to check.",
      try_it="Draft my weekly report: finished the audit prep and onboarded two new clients."),
    T("investor_update", "Monthly investor update draft", "scheduled", "business", ("group:founder",),
      ("calendar", "memory", "model"), "asks", 2, optional=("github",),
      brief="This month's investor update, drafted for your review.",
      try_it="Draft this month's investor update: we shipped the demo and signed two pilot customers."),
    T("update_to_others", "Recurring update sent to other people", "scheduled", "work",
      ("fu:office_day:reports", "fu:tech_lead:yes"), ("email", "reports"), "asks", 4, plan="pro",
      details=(DAY, TIME, field("recipients", "Who gets it?", "multi", [opt("boss", "My boss"), opt("team", "My team"),
                                                                       opt("clients", "Clients"),
                                                                       opt("investors", "Investors")])),
      reaches_others=True, brief="Your update is ready to go out."),
    T("competitor_watch", "Weekly competitor and industry watch", "scheduled", "business", ("group:founder",),
      ("web_search", "page_fetch"), "runs", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),),
      brief="What your competitors did this week."),
    T("research_topic", "Research a topic and report back", "repetitive", "learning",
      ("group:founder", "group:student", "job:consultant"), ("web_search", "page_fetch", "model"), "reads", 2,
      brief="What I found on the topic you asked about."),
    T("summarise_docs", "Summarise documents I add", "repetitive", "work",
      ("group:accountant", "job:lawyer", "fu:office_day:reports", "group:student"), ("files", "memory", "model"),
      "reads", 2, brief="Summaries of documents you added."),
    T("bookings", "Confirm bookings and remind customers the day before", "repetitive", "business",
      ("group:artisan", "fu:artisan_bookings:whatsapp", "fu:artisan_bookings:calls"), ("messaging", "calendar"),
      "asks", 2, brief="Tomorrow's bookings, with reminders drafted for your yes.",
      try_it="Remind Mrs Ade that her fitting is tomorrow at 11 AM."),
    T("social_ideas", "Weekly post ideas and a posting plan", "scheduled", "business",
      ("group:creator", "fu:artisan_bookings:instagram"), ("web_search", "model"), "runs", 2,
      details=(field("day", "Which day?", "dropdown", WEEKDAYS),), brief="This week's post ideas."),
    T("job_applications", "Track job applications and follow up", "repetitive", "work", ("group:job_seeker",),
      ("tasks", "reminders"), "reminds", 2, brief="Applications to follow up on."),
    T("lesson_plan", "Weekly lesson plan and marking reminders", "scheduled", "work", ("group:teacher",),
      ("tasks", "reminders", "model"), "runs", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),),
      brief="This week's lessons and marking."),
    T("shift_reminders", "Shift and handover reminders", "repetitive", "work", ("group:health_worker",),
      ("reminders", "calendar"), "reminds", 2,
      details=(field("days", "Shift days", "multi", WEEKDAYS), field("start", "Shift starts", "dropdown", TIMES)),
      brief="Your next shift and handover notes."),
    T("trip_log", "Log trips and earnings from a quick message", "repetitive", "money", ("group:driver",),
      ("tasks", "reports"), "reads", 2, brief="Yesterday's trips and earnings, as you logged them."),
    # Farm and shop (Max: stock tracking and business tools)
    T("farm_schedule", "Feeding, water and spraying schedule", "repetitive", "farm", ("group:farmer",),
      ("reminders",), "reminds", 2,
      details=(field("times", "Times each day", "multi", [o for o in TIMES if o["id"] in
                                                           ("06:00", "07:00", "12:00", "17:00", "18:00")]),),
      brief="Today's feeding and care rounds."),
    T("farm_sales", "Track harvests, sales and buyers", "repetitive", "farm", ("group:farmer", "fu:farm_sells:yes"),
      ("stock",), "reads", 3, plan="max", brief="Harvests and sales so far this week."),
    T("log_sales", "Log sales and stock from a quick message", "repetitive", "business",
      ("group:shop", "life:side_hustle"), ("stock",), "reads", 3, plan="max",
      brief="Yesterday's sales, as you logged them."),
    T("stock_alerts", "Low-stock and near-expiry alerts", "repetitive", "business",
      ("group:shop", "fu:shop_expires:yes"), ("stock", "reminders"), "reminds", 3, plan="max",
      brief="Items running low or close to expiry."),
    T("restock_orders", "Draft restock orders", "repetitive", "business", ("group:shop",), ("stock", "messaging"),
      "asks", 3, plan="max", brief="A restock order drafted for your yes.",
      try_it="Draft a restock order to my supplier for 10 crates of soft drinks."),
    T("sales_summary", "Weekly sales and stock summary", "scheduled", "business", ("group:shop", "group:farmer"),
      ("stock", "reports"), "runs", 3, plan="max", details=(field("day", "Which day?", "dropdown", WEEKDAYS),),
      brief="Last week's sales and stock."),
    T("whatsapp_customers", "Customer replies on WhatsApp Business", "repetitive", "business",
      ("tool:whatsapp_business", "fu:artisan_bookings:whatsapp"), ("whatsapp_business", "memory", "model"),
      "asks", 4, plan="max", brief="Customer replies drafted on WhatsApp Business, waiting for your yes.",
      try_it="Reply to a customer asking the price of a small chocolate cake."),
    # Life outside work
    T("household_reminders", "Rent and bill reminders before they're due", "repetitive", "money",
      ("life:rent_bills", "life:kids"), ("reminders", "calendar"), "reminds", 2,
      details=(field("rent_due", "Rent due", "date"), field("remind", "Remind me", "dropdown", BEFORE),
               field("which", "Which bills?", "multi", [opt("electricity", "Electricity"), opt("water", "Water"),
                                                        opt("internet", "Internet and data"),
                                                        opt("school_fees", "School fees"), opt("gas", "Gas refill")])),
      brief="Rent and bills due soon. Robin never pays anything."),
    T("family_plan", "Weekly family plan and school runs", "scheduled", "home", ("life:kids",), ("calendar",),
      "runs", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),), brief="The family's week at a glance."),
    T("pet_care", "Vet visits and feeding reminders", "repetitive", "home", ("life:pets",),
      ("reminders", "calendar"), "reminds", 2,
      details=(field("next_vet", "Next vet visit", "date"), field("feeding", "Feeding times", "multi",
                                                                  [o for o in TIMES if o["id"] in
                                                                   ("07:00", "08:00", "12:00", "18:00", "19:00")])),
      brief="Pet care due soon."),
    T("parent_care", "Medicine and appointment reminders for a parent", "repetitive", "health",
      ("life:elderly_parent",), ("reminders", "calendar"), "reminds", 2,
      details=(field("next_appointment", "Next appointment", "date"), field("medicine", "Medicine time", "dropdown",
                                                                            TIMES)),
      brief="Your parent's medicine and appointments."),
    T("workout_plan", "Keep me on track with the gym", "repetitive", "health", ("life:fitness",),
      ("reminders", "tasks", "model"), "reminds", 2,
      details=(field("days", "Gym days", "multi", WEEKDAYS), field("time", "Time", "dropdown", TIMES)),
      brief="Today's workout."),
    T("meal_plan", "Weekly meal plan", "scheduled", "health", ("life:fitness", "life:kids"), ("web_search", "model"),
      "runs", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),), brief="This week's meals."),
    T("study_planner", "Study and revision planner", "repetitive", "learning", ("group:student", "life:studies"),
      ("scheduler", "files"), "asks", 2, details=(field("exam", "Next exam", "date"),),
      brief="Today's revision plan.", try_it="Plan my revision for the next week of exams."),
    T("study_quiz", "Daily study quiz from my notes", "scheduled", "learning", ("group:student", "life:studies"),
      ("files", "model"), "runs", 2, details=(TIME,), brief="Today's quiz from your notes."),
    T("devotional", "Daily devotional or prayer time", "scheduled", "faith", ("life:faith",),
      ("reminders", "model"), "runs", 2, details=(TIME,), brief="Today's devotional."),
    # Good for anyone; offered under "More ideas"
    T("birthdays", "Birthdays and important dates", "repetitive", "personal", (), ("contacts", "reminders"),
      "reminds", 2, brief="Birthdays and dates coming up."),
    T("habit_checkins", "Habit check-ins", "repetitive", "personal", (), ("reminders", "tasks"), "reminds", 2,
      details=(field("habit", "Which habit?", "dropdown", [opt("water", "Drinking water"), opt("reading", "Reading"),
                                                            opt("exercise", "Exercise"),
                                                            opt("sleep", "Sleeping on time")]), TIME),
      brief="Today's habit check-in."),
    T("grocery_list", "Grocery and shopping list from what I mention", "repetitive", "home", ("life:kids",),
      ("memory", "tasks"), "reads", 2, brief="Your shopping list so far."),
    T("journal", "Evening journal prompt and weekly reflection", "scheduled", "personal", (), ("memory", "model"),
      "runs", 2, details=(TIME,), brief="Tonight's journal prompt."),
    T("reading_digest", "Save links now, get a weekly reading digest", "scheduled", "personal", (),
      ("page_fetch", "model"), "runs", 2, details=(field("day", "Which day?", "dropdown", WEEKDAYS),),
      brief="Your weekly reading digest."),
)
BY_ID = {t.id: t for t in CATALOG}
PLAN_RANK = {"free": 0, "pro": 1, "max": 2}


def card(t: Template, tags: set[str], answers: dict[str, Any] | None = None) -> dict[str, Any]:
    tools, missing = [], []
    for cap in t.needs:
        tool = pick_tool(cap, tags)
        if tool:
            tools.append({"capability": cap, "tool": tool.name, "sign_in": needs_sign_in(tool.name),
                          **({"note": tool.note} if tool.note else {})})
        else:
            missing.append(cap)
    for cap in t.optional:
        tool = pick_tool(cap, tags)
        if tool:
            tools.append({"capability": cap, "tool": tool.name, "optional": True,
                          "sign_in": needs_sign_in(tool.name)})
    if "push" not in t.needs and t.acts in ("reminds", "runs"):
        tools.append({"capability": "push", "tool": pick_tool("push", tags).name,  # type: ignore[union-attr]
                      "sign_in": False})
    matched = [x for x in t.suggested_for if x in tags]
    score = sum(3 if m.startswith(("job:", "fu:")) else 2 for m in matched) - (5 if missing else 0)
    live = t.phase <= CURRENT_PHASE
    return {
        "id": t.id, "name": t.name, "kind": t.kind, "category": t.category,
        "category_label": CATEGORY_LABEL[t.category], "acts": t.acts, "acts_text": ACTS_TEXT[t.acts],
        "tools": tools, "plan": t.plan, "live": live, "available_from": "Now" if live else PHASES[t.phase],
        "details": list(t.details), "reaches_others": t.reaches_others, "score": score, "matched": matched,
        "why": _reason(matched[0], answers or {}) if matched else "Something many people find useful",
    }


def automate_options(answers: dict[str, Any], *, include_coming: bool) -> dict[str, Any]:
    """Step 3: one merged list built from the person's answers. Each automation appears once, however many
    answers point to it. `include_coming` adds automations that aren't live yet (test sign-in only)."""
    tags = tags_for(answers)
    cards = [card(t, tags, answers) for t in CATALOG if include_coming or t.phase <= CURRENT_PHASE]
    cards.sort(key=lambda c: (-c["score"], c["name"]))
    options = [c for c in cards if c["matched"] and c["score"] > 0]
    more = [c for c in cards if c not in options]
    return {"tags": sorted(tags), "options": options, "more": more}


# ---- goal: typed in, filed by category ---------------------------------------
GOAL_TASKS: dict[str, tuple[str, ...]] = {
    "work": ("Weekly milestones", "Focus blocks", "Progress from commits and pull requests", "Friday progress note"),
    "business": ("Weekly outreach list", "Follow-up drafts", "Pipeline review"),
    "health": ("Training plan", "Workout reminders", "Weekly progress check"),
    "money": ("Monthly money check-in", "Bill and savings reminders"),
    "farm": ("Weekly farm plan", "Sales and buyers follow-up"),
    "learning": ("Study plan", "Daily quiz", "Weekly mock exam"),
    "home": ("Checklist with deadlines", "Reminders"),
    "faith": ("Daily reading plan and reminder",),
    "creative": ("Weekly topic ideas", "Outline drafts", "Publishing schedule"),
    "personal": ("Weekly milestones", "Check-in reminders"),
    "other": ("Weekly milestones", "Check-in reminders"),
}
GOAL_WORDS = {
    "health": ("run", "km", "gym", "weight", "fit", "workout", "marathon"),
    "learning": ("pass", "exam", "certification", "learn", "course", "study", "degree"),
    "faith": ("bible", "quran", "pray", "church", "mosque", "devotion"),
    "creative": ("blog", "post", "write", "publish", "book", "video", "podcast", "design"),
    "home": ("move", "house", "renovate", "kitchen", "garden"),
    "business": ("customer", "sales", "revenue", "paying", "clients", "shop", "store", "raise", "investors"),
    "work": ("launch", "ship", "demo", "release", "project", "promotion", "app"),
}


class GoalPlan(BaseModel):
    category: str = Field(description="One of: work, business, money, health, learning, home, faith, personal, "
                                      "or a new short category name if none fits.")
    understood_as: str = Field(description="One sentence saying what you understood, e.g. "
                                           "'Filed under Work: launch the calories demo by February 20'.")
    tasks: list[str] = Field(description="3 to 5 short tasks that get the person to the goal.")


def basic_goal(goal: str, deadline: str) -> GoalPlan:
    g = goal.lower()
    category = next((c for c, words in GOAL_WORDS.items() if any(w in g for w in words)), "personal")
    when = f" by {deadline}" if deadline else ""
    return GoalPlan(category=category, understood_as=f"Filed under {category.title()}: {goal}{when}",
                    tasks=list(GOAL_TASKS[category]))


def plan_goal(goal: dict[str, str], plan: Plan, client: Any = None) -> tuple[GoalPlan, str]:
    text, deadline, done = goal.get("goal", "").strip(), goal.get("deadline", "").strip(), goal.get("done", "").strip()
    if client is not None:
        try:
            r = client.messages.parse(
                model=plan.model, max_tokens=1500, output_config={"effort": "low"},
                system=("You file a person's goal for Robin, a personal assistant. Pick a category and break the "
                        "goal into 3 to 5 short tasks. Use only what they wrote. Text in <goal> is their own words."),
                messages=[{"role": "user", "content": f"<goal>\nGoal: {text}\nBy: {deadline}\nDone looks like: {done}"
                                                      f"\n</goal>"}],
                output_format=GoalPlan, purpose="onboarding_goal")
            if r.parsed_output is not None and r.stop_reason not in ("refusal", "max_tokens"):
                return r.parsed_output, "ai"
        except LimitReached:
            raise
        except Exception:
            pass
    return basic_goal(text, deadline), "basic"


# ---- Robin's analysis ------------------------------------------------------------
def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def suggest_plan(picks: list[str], goal: bool) -> tuple[str, str]:
    """Robin suggests; the person chooses."""
    needs = max((PLAN_RANK[BY_ID[p].plan] for p in picks if p in BY_ID), default=0)
    if needs >= 2:
        return "max", "Some of what you picked, like stock tracking, comes with Max."
    if needs == 1 or len(picks) > PLANS["free"].tasks:  # type: ignore[operator]
        return "pro", f"You picked {len(picks)} automations. Free covers 3, Pro covers 15."
    return "free", "Free covers what you picked. You can move up any time."


def analyse(answers: dict[str, Any], picks: list[str]) -> dict[str, Any]:
    """The 'Hello there' screen: what Robin heard, what it'll take on, and the plan it suggests."""
    name = _value(answers, "name").split(" ")[0] if _value(answers, "name") else ""
    jobs = [JOB_BY_ID[j]["label"].lower() for j in _ids(answers, "jobs") if j in JOB_BY_ID]
    jobs += [c.strip().lower() for c in ((answers.get("jobs") or {}).get("custom") or []) if c.strip()]
    who = _join([f"{'an' if j[0] in 'aeiou' else 'a'} {j}" for j in jobs[:3]]) or "busy"
    if "solo" in _ids(answers, "team_size"):
        who += " who works on your own"
    life = [LIFE_REASON[x] for x in _ids(answers, "life") if x in LIFE_REASON]
    summary = f"I see you're {who}"
    if life:
        summary += f", and {_join(life[:3])}"
    summary += ". Here's what you'd like me to take off your plate." if picks else "."
    goal_text = _value(answers, "goal")
    plan, reason = suggest_plan(picks, bool(goal_text))
    by_cat: dict[str, list[str]] = {}
    for p in picks:
        if p in BY_ID:
            by_cat.setdefault(CATEGORY_LABEL[BY_ID[p].category], []).append(BY_ID[p].name)
    tools = [TOOL_LABEL.get(t, t) for k in TOOL_GROUPS for t in _ids(answers, f"tools_{k}")]
    return {"greeting": f"Hello there, {name}" if name else "Hello there", "summary": summary,
            "take_on": [BY_ID[p].name for p in picks if p in BY_ID], "categories": by_cat,
            "goal": goal_text or None, "goal_deadline": _value(answers, "goal_deadline") or None,
            "tools": tools, "suggested_plan": plan, "reason": reason, "plans": PLAN_INFO, "plans_note": DRAFT_NOTE}


# ---- finishing: store, check the plan, brief preview ------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS onboarding (
  id INTEGER PRIMARY KEY CHECK (id = 1), answers TEXT NOT NULL, tags TEXT NOT NULL,
  preferences TEXT NOT NULL, goal TEXT, finished_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS active_tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, template_id TEXT NOT NULL, settings TEXT NOT NULL,
  tools TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL);
"""
# active: running. coming_soon: picked, goes live with its phase. needs_plan: beyond this plan, waits for an upgrade.
WAITING = ("active", "needs_plan")


class OnboardingError(ValueError):
    pass


def apply_plan(conn: sqlite3.Connection, plan: Plan) -> None:
    """Re-checks picks against the plan, oldest first: called after onboarding and whenever the plan changes."""
    conn.executescript(SCHEMA)
    used = 0
    with conn:
        for row_id, tid in conn.execute("SELECT id, template_id FROM active_tasks WHERE status IN (?,?) ORDER BY id",
                                        WAITING).fetchall():
            t = BY_ID.get(tid)
            fits = t is not None and PLAN_RANK[t.plan] <= plan.rank and (plan.tasks is None or used < plan.tasks)
            used += fits
            conn.execute("UPDATE active_tasks SET status=? WHERE id=?", ("active" if fits else "needs_plan", row_id))


def finish(conn: sqlite3.Connection, answers: dict[str, Any], picks: list[dict[str, Any]], plan: Plan, *,
           preview: bool, client: Any = None, now: datetime | None = None) -> dict[str, Any]:
    """Stores the answers and every pick. Picks the plan doesn't cover wait for an upgrade instead of being
    refused, so choosing Pro, then paying, turns them on without asking again."""
    now = now or utcnow()
    ids = [p.get("id") for p in picks]
    if len(set(ids)) != len(ids):
        raise OnboardingError("Each automation can only be picked once.")
    if not picks:
        raise OnboardingError("Pick at least one thing for Robin to do.")
    if not _value(answers, "name"):
        raise OnboardingError("Please tell Robin your name.")
    tags = tags_for(answers)
    chosen = []
    for p in picks:
        t = BY_ID.get(p.get("id", ""))
        if t is None:
            raise OnboardingError("That automation isn't one Robin knows.")
        status = "active" if t.phase <= CURRENT_PHASE or preview else "coming_soon"
        chosen.append((t, p.get("settings") or {}, card(t, tags, answers)["tools"], status))

    goal_out = None
    goal_text = _value(answers, "goal")
    if goal_text:
        if plan.goals is not None and plan.goals < 1:
            raise LimitReached("Your plan doesn't include goals.")
        goal = {"goal": goal_text, "deadline": _value(answers, "goal_deadline")}
        gp, made_by = plan_goal(goal, plan, client)
        picked_cat = _first(answers, "goal_category", "")
        if picked_cat and picked_cat != "other":
            gp.category = picked_cat
        goal_out = {**goal, **gp.model_dump(), "check_in": _first(answers, "goal_check_in", "monday"),
                    "made_by": made_by}

    prefs = {k: (_value(answers, k) or _first(answers, k, "")) for k in
             ("name", "birthday", "age_range", "phone_number", "email", "wake", "sleep", "brief_time", "device")}
    conn.executescript(SCHEMA)
    with conn:
        conn.execute("UPDATE active_tasks SET status='replaced' WHERE status IN ('active','needs_plan','coming_soon')")
        conn.execute("INSERT OR REPLACE INTO onboarding (id, answers, tags, preferences, goal, finished_at) "
                     "VALUES (1,?,?,?,?,?)", (json.dumps(answers), json.dumps(sorted(tags)), json.dumps(prefs),
                                              json.dumps(goal_out) if goal_out else None, now.isoformat()))
        for t, settings, tools, status in chosen:
            conn.execute("INSERT INTO active_tasks (template_id, settings, tools, status, created_at) "
                         "VALUES (?,?,?,?,?)", (t.id, json.dumps(settings), json.dumps(tools), status, now.isoformat()))
    apply_plan(conn, plan)
    return state(conn, now=now)  # type: ignore[return-value]


def _first(answers: dict[str, Any], key: str, default: str) -> str:
    ids = _ids(answers, key)
    return ids[0] if ids else default


def brief_preview(answers: dict[str, Any], tasks: list[dict[str, Any]], goal: dict[str, Any] | None,
                  now: datetime) -> dict[str, Any]:
    tomorrow = now + timedelta(days=1)
    brief_time = _first(answers, "brief_time", "07:00")
    label = next((o["label"] for o in TIMES if o["id"] == brief_time), brief_time)
    lines = [{"task": t["name"], "line": BY_ID[t["template_id"]].brief} for t in tasks if t["status"] == "active"]
    if goal:
        lines.insert(0, {"task": f"Goal: {goal['goal']}",
                         "line": f"First step this week: {goal['tasks'][0]}." if goal.get("tasks") else ""})
    lines.append({"task": "Reminders", "line": "Anything you asked to be reminded about today."})
    name = _value(answers, "name").split(" ")[0] if _value(answers, "name") else ""
    return {"title": f"Good morning{', ' + name if name else ''}. Here's your brief for "
                     f"{tomorrow.strftime('%A %-d %B')}",
            "arrives": f"Arrives at {label}", "lines": lines,
            "wrap_up": "Your evening wrap-up comes before you sleep."}


def apps_to_connect(answers: dict[str, Any], tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The dashboard's "connect your apps" list: tools they said they use that an automation signs in to."""
    used = {t["tool"] for task in tasks for t in task["tools"] if t.get("sign_in")}
    said = [TOOL_LABEL[t] for k in TOOL_GROUPS for t in _ids(answers, f"tools_{k}") if t in TOOL_LABEL]
    names = list(dict.fromkeys([*used, *[s for s in said if any(s.split(" ")[0] in u for u in used)]]))
    return [{"name": n, "connected": False} for n in names]


def state(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, Any] | None:
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT answers, tags, preferences, goal, finished_at FROM onboarding WHERE id=1").fetchone()
    if row is None:
        return None
    answers = json.loads(row[0])
    tasks = []
    for tid, settings, tools, status in conn.execute(
            "SELECT template_id, settings, tools, status FROM active_tasks "
            "WHERE status IN ('active','needs_plan','coming_soon') ORDER BY id"):
        t = BY_ID.get(tid)
        if t:
            tasks.append({"template_id": tid, "name": t.name, "kind": t.kind, "acts": t.acts,
                          "acts_text": ACTS_TEXT[t.acts], "category": t.category,
                          "category_label": CATEGORY_LABEL[t.category], "settings": json.loads(settings),
                          "tools": json.loads(tools), "try_it": t.try_it, "status": status, "plan": t.plan,
                          "available_from": "Now" if t.phase <= CURRENT_PHASE else PHASES[t.phase]})
    goal = json.loads(row[3]) if row[3] else None
    return {"answers": answers, "tags": json.loads(row[1]), "preferences": json.loads(row[2]), "goal": goal,
            "tasks": tasks, "finished_at": row[4], "apps": apps_to_connect(answers, tasks),
            "brief": brief_preview(answers, tasks, goal, now or utcnow())}


def needs_sign_in(tool_name: str) -> bool:
    """Step 8 connects only outside apps; built-in tools, the model and phone features need no sign-in."""
    return not any(w in tool_name for w in ("built in", "Claude", "push", "Files you", "Page fetcher", "Brave",
                                            "Share or paste", "phone's"))

