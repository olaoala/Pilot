"""Onboarding, as designed in "Autopilot: Onboarding and Free Tier Task Mapping".

Eight steps, about 20 questions, every one a multi-select or quick pick with "other":

  1 Sign up                      (phone code or Google; test accounts skip it)
  2 About you                    3 to 4 questions; follow-ups adapt to the role
  3 Your categories              pre-ticked from step 2; remove or add your own
  4 What eats your time          one question per kept category, then an optional goal
  5 Tools you already use        become tool tags (tool:gmail, phone:ios, ...)
  6 Pick your tasks              ranked cards from the starter catalogue; 3 on free
  7 Set up each picked task      1 to 2 questions each
  8 Permissions and preferences  tools to connect, never-touch list, language, tone,
                                 pushiness, waking hours, morning brief time
  then a preview of tomorrow's morning brief.

Answers become tags, tags rank task templates, and each template's capabilities are
mapped to the named tool that fits the person (Google Calendar for a Gmail user,
Outlook through Microsoft Graph for an Outlook user, the phone calendar otherwise).
The server, not the app, enforces the free plan: 1 goal and 3 tasks.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from .entitlements import LimitReached, Plan
from .gate import utcnow

CURRENT_PHASE = 1   # Phase 1: Core spine. Templates from later phases aren't live yet.
PHASES = {2: "Phase 2 (weeks 7 to 12)", 3: "Phase 3 (weeks 13 to 18)", 4: "Phase 4 (weeks 19 to 26)"}


# ---- questions -------------------------------------------------------------
def opt(id: str, label: str) -> dict[str, str]:
    return {"id": id, "label": label}


def q(id: str, step: int, label: str, options: list[dict[str, str]], *, kind: str = "multi",
      other: bool = True, help: str = "", show_if: dict[str, list[str]] | None = None,
      category: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": id, "step": step, "label": label, "type": kind, "options": options,
                           "other": other}
    if help:
        out["help"] = help
    if show_if:
        out["show_if"] = show_if   # show only if one of these options was picked in that question
    if category:
        out["category"] = category  # step 4: shown only if this category was kept
    return out


ROLES = [opt("student", "Student"), opt("employee", "Employee"), opt("founder", "Founder or business owner"),
         opt("shop", "Shop or market trader"), opt("freelancer", "Freelancer"),
         opt("health_worker", "Health worker"), opt("parent", "Parent or carer"), opt("pet_owner", "Pet owner"),
         opt("creator", "Content creator"), opt("job_seeker", "Looking for work")]

CATEGORIES = [opt("personal", "Personal"), opt("home", "Home"), opt("work", "Work"), opt("business", "Business"),
              opt("fitness", "Fitness"), opt("learning", "Learning"), opt("faith", "Faith"),
              opt("creative", "Creative")]

# Step 3 starts with these ticked, from the roles picked in step 2.
CATEGORY_DEFAULTS: dict[str, list[str]] = {
    "*": ["personal"],
    "student": ["learning"], "employee": ["work"], "founder": ["work", "business"], "shop": ["business"],
    "freelancer": ["work", "business"], "health_worker": ["work"], "parent": ["home"], "pet_owner": ["home"],
    "creator": ["creative", "business"], "job_seeker": ["work", "learning"],
}

PAINS: dict[str, list[dict[str, str]]] = {
    "work": [opt("messages", "Replying to messages"), opt("chasing", "Chasing people who go quiet"),
             opt("meetings", "Meetings and preparing for them"), opt("planning", "Planning my week"),
             opt("reports", "Writing reports and updates"), opt("reading", "Reading long documents"),
             opt("email", "Too much email"), opt("code_reviews", "Keeping up with code and pull requests"),
             opt("clashes", "Calendar clashes"), opt("notes", "Turning meeting notes into actions")],
    "business": [opt("customer_messages", "Replying to customers"), opt("chasing", "Chasing people who go quiet"),
                 opt("stock", "Tracking stock"), opt("restock", "Ordering and restocking"),
                 opt("investor_updates", "Updates to investors or partners"),
                 opt("competitors", "Keeping up with competitors"), opt("social", "Social media posts"),
                 opt("feedback", "Making sense of customer feedback"), opt("research", "Researching things")],
    "personal": [opt("remembering", "Remembering things"), opt("dates", "Birthdays and important dates"),
                 opt("links", "Reading I keep saving for later"), opt("journal", "Journaling and reflecting"),
                 opt("habits", "Sticking to habits"), opt("pet_care", "Pet care")],
    "home": [opt("bills", "School fees, bills and refills"), opt("groceries", "Groceries and shopping lists"),
             opt("chores", "Chores"), opt("family_plan", "The family's week"), opt("pet_care", "Pet care")],
    "learning": [opt("studying", "Studying and revision"), opt("quiz", "Testing myself"),
                 opt("research", "Researching a topic"), opt("news", "Keeping up with news or prices")],
    "fitness": [opt("workouts", "Sticking to workouts"), opt("meals", "Planning meals")],
    "faith": [opt("devotion", "Daily devotion or prayer time")],
    "creative": [opt("ideas", "Coming up with ideas"), opt("social", "Planning posts"),
                 opt("publishing", "Publishing on schedule")],
    "custom": [opt("remembering", "Remembering things"), opt("planning", "Planning"),
               opt("messages", "Replying to messages"), opt("research", "Researching things")],
}
CATEGORY_LABEL = {c["id"]: c["label"] for c in CATEGORIES}

TOOLS = [opt("google_calendar", "Google Calendar"), opt("outlook_calendar", "Outlook calendar"),
         opt("phone_calendar", "My phone's calendar"), opt("gmail", "Gmail"), opt("outlook_mail", "Outlook mail"),
         opt("whatsapp_personal", "WhatsApp"), opt("whatsapp_business", "WhatsApp Business"),
         opt("slack", "Slack"), opt("teams", "Microsoft Teams"), opt("github", "GitHub"), opt("notion", "Notion"),
         opt("google_docs", "Google Docs or Drive"), opt("spreadsheets", "Spreadsheets"),
         opt("notes", "A notes app")]

NEVER_TOUCH = [opt("finance", "Money, banking and payments"), opt("health", "Health records"),
               opt("family_chats", "Family chats"), opt("personal_email", "Personal email"),
               opt("photos", "Photos"), opt("work_email", "Work email")]

TIMES = [opt(f"{h:02d}:00", f"{(h - 1) % 12 + 1} {'a.m.' if h < 12 else 'p.m.'}") for h in range(4, 24)]


def questions() -> dict[str, Any]:
    """Every onboarding question, grouped by step. Per-task questions (step 7) come with the tasks."""
    qs = [
        # Step 2: About you (3 to 4 questions; follow-ups adapt)
        q("role", 2, "What do you do?", ROLES, help="Pick all that apply."),
        q("founder_codes", 2, "Do you write code?", [opt("yes", "Yes"), opt("no", "No")], kind="single",
          other=False, show_if={"role": ["founder"]}),
        q("team_size", 2, "How big is your team?",
          [opt("solo", "Just me"), opt("2_10", "2 to 10"), opt("11_50", "11 to 50"), opt("50_plus", "More than 50")],
          kind="single", other=False, show_if={"role": ["founder", "employee"]}),
        q("shop_sells", 2, "What do you sell?",
          [opt("food", "Food and drinks"), opt("provisions", "Provisions"), opt("clothing", "Clothing"),
           opt("electronics", "Phones and electronics"), opt("beauty", "Beauty"), opt("pharmacy", "Medicines")],
          show_if={"role": ["shop"]}),
        q("shop_expires", 2, "Do any of your items expire?", [opt("yes", "Yes"), opt("no", "No")],
          kind="single", other=False, show_if={"role": ["shop"]}),
        q("study_level", 2, "What are you studying for?",
          [opt("secondary", "Secondary school"), opt("university", "University"),
           opt("professional", "A professional exam")], kind="single", show_if={"role": ["student"]}),
        # Step 3: Your categories
        q("categories", 3, "Which parts of your life should Autopilot help with?", CATEGORIES,
          help="We ticked some from your answers. Untick any that don't apply, or add your own."),
        # Step 4: What eats your time (one per kept category), then an optional goal
        *[q(f"pains_{c}", 4, f"{CATEGORY_LABEL.get(c, 'Your other categories')}: which of these take too "
            f"much of your day?", PAINS[c], category=c) for c in PAINS],
        # Step 5: Tools you already use
        q("tools", 5, "Which of these do you already use?", TOOLS, help="Pick all that apply."),
        q("phone", 5, "Which phone do you use?", [opt("ios", "iPhone"), opt("android", "Android")],
          kind="single", other=False),
        # Step 8: Permissions and preferences
        q("never_touch", 8, "Anything Autopilot must never touch?", NEVER_TOUCH),
        q("language", 8, "Which language should Autopilot write in?", [opt("en", "English")], kind="single"),
        q("tone", 8, "How should messages sound?",
          [opt("warm", "Warm and friendly"), opt("short", "Short and direct"), opt("formal", "Formal")],
          kind="single", other=False),
        q("pushiness", 8, "How hard should Autopilot nudge you?",
          [opt("gentle", "Gently"), opt("normal", "Normally"), opt("firm", "Firmly")], kind="single", other=False),
        q("wake", 8, "When do you usually wake up?", TIMES, kind="single", other=False),
        q("sleep", 8, "When do you usually go to sleep?", TIMES, kind="single", other=False),
        q("brief_time", 8, "When should your morning brief arrive?", TIMES, kind="single", other=False),
    ]
    return {
        "steps": [
            {"step": 1, "title": "Sign up", "purpose": "Sign in with your phone or Google."},
            {"step": 2, "title": "About you", "purpose": "So Autopilot knows what kind of help fits you."},
            {"step": 3, "title": "Your categories", "purpose": "The parts of your life Autopilot will organise."},
            {"step": 4, "title": "What eats your time", "purpose": "The main thing Autopilot uses to suggest tasks."},
            {"step": 5, "title": "Tools you already use", "purpose": "Decides which apps each task works through."},
            {"step": 6, "title": "Pick your tasks",
             "purpose": "Tasks matched to your answers. The free plan includes 3."},
            {"step": 7, "title": "Set up each task", "purpose": "Only what each task needs to run."},
            {"step": 8, "title": "Permissions and preferences",
             "purpose": "What to connect, what's off limits, and how Autopilot should behave."},
        ],
        "questions": qs,
        "category_defaults": CATEGORY_DEFAULTS,
        "goal": {"step": 4, "label": "Do you have one goal you're working towards? (optional)",
                 "fields": [{"id": "goal", "label": "Your goal", "placeholder": "Launch the calories demo"},
                            {"id": "deadline", "label": "By when?", "placeholder": "February 20"},
                            {"id": "done", "label": "What does done look like?",
                             "placeholder": "Ten people have used it"}]},
    }


# ---- tools: capability -> named tool for this person ------------------------
@dataclass(frozen=True)
class NamedTool:
    name: str
    when: tuple[str, ...] = ()      # any of these tags; empty means always fits
    note: str = ""


CAPABILITIES: dict[str, tuple[NamedTool, ...]] = {
    "model": (NamedTool("Claude Haiku 5.5"),),
    "memory": (NamedTool("Autopilot memory (built in)"),),
    "reminders": (NamedTool("Autopilot reminders (built in)"),),
    "scheduler": (NamedTool("Autopilot scheduler (built in)"),),
    "tasks": (NamedTool("Autopilot tasks and goals (built in)"),),
    "reports": (NamedTool("Autopilot reports (built in)"),),
    "stock": (NamedTool("Autopilot stock tracker (built in)"),),
    "files": (NamedTool("Files you upload"),),
    "calendar": (NamedTool("Google Calendar", ("tool:google_calendar", "tool:gmail")),
                 NamedTool("Outlook calendar (Microsoft Graph)", ("tool:outlook_calendar", "tool:outlook_mail")),
                 NamedTool("Your phone's calendar")),
    "email": (NamedTool("Gmail", ("tool:gmail",)), NamedTool("Outlook mail (Microsoft Graph)", ("tool:outlook_mail",))),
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


# ---- starter task catalogue --------------------------------------------------
Acts = Literal["asks", "runs", "reminds", "reads"]
ACTS_TEXT = {"asks": "Asks you first", "runs": "Runs on its own, only for you",
             "reminds": "Only reminds you", "reads": "Only reads, never sends"}


def setup_q(id: str, label: str, options: list[dict[str, str]], kind: str = "single",
            other: bool = True) -> dict[str, Any]:
    return {"id": id, "label": label, "type": kind, "options": options, "other": other}


DAY = setup_q("day", "Which day?", [opt(d.lower(), d) for d in
                                    ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")]
              + [opt("daily", "Every day")], other=False)
TIME = setup_q("time", "What time?", TIMES, other=False)
WHOSE = setup_q("whose", "Whose messages?", [opt("clients", "Clients"), opt("investors", "Investors"),
                                             opt("team", "My team"), opt("customers", "Customers"),
                                             opt("everyone", "Everyone")], kind="multi")
WAIT = setup_q("after", "Follow up after how long?", [opt("1d", "1 day"), opt("2d", "2 days"), opt("3d", "3 days"),
                                                      opt("1w", "A week")], other=False)


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    kind: Literal["repetitive", "scheduled"]
    category: str
    suggested_for: tuple[str, ...]          # tags: pain:x, role:x, cat:x
    needs: tuple[str, ...]                  # required capabilities
    acts: Acts
    phase: int
    optional: tuple[str, ...] = ()
    plan: Literal["free", "paid"] = "free"
    setup: tuple[dict[str, Any], ...] = ()
    reaches_others: bool = False
    brief: str = ""                         # line in the morning brief preview
    try_it: str = ""                        # a sample request for "try this now" (asks-first tasks)


T = Template
CATALOG: tuple[Template, ...] = (
    # Repetitive (design: 14)
    T("draft_replies", "Draft replies to messages I haven't answered", "repetitive", "work",
      ("pain:messages", "pain:customer_messages", "pain:email"), ("messaging", "memory", "model"), "asks", 2,
      setup=(WHOSE,), brief="Replies drafted for messages you haven't answered, waiting for your yes.",
      try_it="Reply to a client who asked when the project will be ready, and say we're on track for Friday."),
    T("follow_up", "Follow up when someone goes quiet", "repetitive", "work", ("pain:chasing",),
      ("memory", "messaging", "model"), "asks", 2, setup=(WAIT, WHOSE),
      brief="Follow-ups proposed for people who've gone quiet.",
      try_it="Follow up with a client who hasn't replied to my proposal in 2 days."),
    T("email_to_tasks", "Turn emails into tasks and reminders", "repetitive", "work", ("pain:email",),
      ("email", "tasks", "reminders"), "reads", 2, brief="New tasks filed from yesterday's email."),
    T("meeting_prep", "Meeting prep before each event", "repetitive", "work", ("pain:meetings", "cat:work"),
      ("calendar", "memory"), "reads", 2, optional=("web_search",),
      setup=(setup_q("how_early", "How long before each meeting?",
                     [opt("15m", "15 minutes"), opt("1h", "1 hour"), opt("morning", "In the morning brief")],
                     other=False),),
      brief="Notes for today's meetings."),
    T("calendar_clashes", "Resolve calendar clashes across categories", "repetitive", "work",
      ("pain:clashes", "role:parent"), ("calendar",), "asks", 2, brief="Any clashes in your day, with a fix to approve."),
    T("habit_checkins", "Habit check-ins", "repetitive", "personal", ("pain:habits", "pain:remembering"),
      ("reminders", "tasks"), "reminds", 2,
      setup=(setup_q("habit", "Which habit?", [opt("water", "Drinking water"), opt("reading", "Reading"),
                                               opt("exercise", "Exercise"), opt("sleep", "Sleeping on time")]), TIME),
      brief="Today's habit check-in."),
    T("study_planner", "Study and revision planner", "repetitive", "learning", ("pain:studying", "role:student"),
      ("scheduler", "files"), "asks", 2,
      setup=(setup_q("exam", "When is your exam?", [opt("1m", "Within a month"), opt("3m", "Within 3 months"),
                                                    opt("later", "Later")]),),
      brief="Today's revision plan.", try_it="Plan my revision for the next week of exams."),
    T("summarise_docs", "Summarise documents I add", "repetitive", "work", ("pain:reading", "pain:reports"),
      ("files", "memory", "model"), "reads", 2, brief="Summaries of documents you added."),
    T("research_topic", "Research a topic and report back", "repetitive", "business",
      ("pain:research", "role:founder"), ("web_search", "page_fetch", "model"), "reads", 2,
      brief="What I found on the topic you asked about."),
    T("household_reminders", "Household reminders (school fees, refills, bills)", "repetitive", "home",
      ("pain:bills", "role:parent"), ("reminders", "calendar"), "reminds", 2,
      setup=(setup_q("which", "Which ones?", [opt("school_fees", "School fees"), opt("electricity", "Electricity"),
                                              opt("gas", "Gas refill"), opt("water", "Water"),
                                              opt("internet", "Internet and data"), opt("rent", "Rent")],
                     kind="multi"),),
      brief="Household things due soon. Autopilot never pays anything."),
    T("log_sales", "Log sales and stock from a quick message", "repetitive", "business",
      ("pain:stock", "role:shop"), ("stock",), "reads", 3, brief="Yesterday's sales, as you logged them."),
    T("stock_alerts", "Low-stock and near-expiry alerts", "repetitive", "business",
      ("pain:stock", "role:shop", "shop:expires"), ("stock", "reminders"), "reminds", 3,
      brief="Items running low or close to expiry."),
    T("restock_orders", "Draft restock orders", "repetitive", "business", ("pain:restock", "role:shop"),
      ("stock", "messaging"), "asks", 3, brief="A restock order drafted for your yes.",
      try_it="Draft a restock order to my supplier for 10 crates of soft drinks."),
    T("whatsapp_customers", "Customer replies on WhatsApp Business", "repetitive", "business",
      ("pain:customer_messages", "tool:whatsapp_business"), ("whatsapp_business", "memory", "model"), "asks", 4,
      brief="Customer replies drafted on WhatsApp Business, waiting for your yes.",
      try_it="Reply to a customer asking the price of a small chocolate cake."),
    # Scheduled (design: 6)
    T("weekly_review", "Weekly goal and task review", "scheduled", "personal", ("cat:personal", "cat:work"),
      ("tasks", "reports"), "runs", 2, setup=(DAY, TIME), brief="Your weekly review is due."),
    T("weekly_plan", "Weekly plan for the week ahead", "scheduled", "work", ("pain:planning",),
      ("calendar", "tasks", "reminders"), "runs", 2, setup=(DAY, TIME), brief="Your plan for the week ahead."),
    T("topic_digest", "Daily or weekly topic digest", "scheduled", "learning", ("pain:research", "pain:news"),
      ("web_search", "page_fetch"), "runs", 2,
      setup=(setup_q("topic", "Which topic?", [opt("tech", "Tech"), opt("prices", "Prices"),
                                               opt("news", "Nigerian news"), opt("industry", "My industry")]),
             DAY), brief="Your topic digest."),
    T("family_plan", "Weekly family or household plan", "scheduled", "home", ("pain:family_plan", "role:parent"),
      ("calendar",), "runs", 2, setup=(DAY, TIME), brief="The family's week at a glance."),
    T("sales_summary", "Weekly sales and stock summary", "scheduled", "business", ("role:shop", "pain:stock"),
      ("stock", "reports"), "runs", 3, setup=(DAY, TIME), brief="Last week's sales and stock."),
    T("update_to_others", "Recurring update sent to other people", "scheduled", "work",
      ("pain:reports", "pain:investor_updates"), ("email", "reports"), "asks", 4, plan="paid",
      setup=(DAY, TIME, setup_q("recipients", "Who gets it? You confirm the recipients and content once.",
                                [opt("boss", "My boss"), opt("team", "My team"), opt("clients", "Clients"),
                                 opt("investors", "Investors")], kind="multi")),
      reaches_others=True, brief="Your update is ready to go out."),
    # More tasks (added after the demo)
    T("github_standup", "Daily stand-up summary from GitHub", "scheduled", "work",
      ("pain:code_reviews", "founder:codes", "tool:github"), ("github", "model"), "runs", 2,
      setup=(TIME,), brief="Yesterday's commits and pull requests, summarised."),
    T("pr_nudge", "Nudge me when a pull request waits over a day", "repetitive", "work",
      ("pain:code_reviews", "tool:github"), ("github",), "reminds", 2, brief="Pull requests waiting on you."),
    T("notes_to_actions", "Turn meeting notes into action items", "repetitive", "work", ("pain:notes", "pain:meetings"),
      ("files", "tasks", "model"), "reads", 2, brief="Action items from your last meeting."),
    T("focus_blocks", "Plan my focus blocks for tomorrow", "repetitive", "work", ("pain:planning", "role:founder"),
      ("calendar",), "asks", 2, brief="Focus blocks for today, added after your yes.",
      try_it="Plan two focus blocks for tomorrow morning."),
    T("inbox_sort", "Sort my inbox by urgency each morning", "repetitive", "work", ("pain:email",), ("email",),
      "reads", 2, brief="Your inbox, sorted by what's urgent."),
    T("investor_update", "Monthly investor update draft", "scheduled", "business", ("pain:investor_updates",),
      ("calendar", "memory", "model"), "asks", 2, optional=("github",), setup=(DAY,),
      brief="This month's investor update, drafted for your review.",
      try_it="Draft this month's investor update: we shipped the demo and signed two pilot customers."),
    T("competitor_watch", "Weekly competitor and industry watch", "scheduled", "business", ("pain:competitors",),
      ("web_search", "page_fetch"), "runs", 2, setup=(DAY,), brief="What your competitors did this week."),
    T("feedback_digest", "Weekly customer feedback digest", "scheduled", "business", ("pain:feedback",),
      ("email", "model"), "runs", 2, setup=(DAY,), brief="What customers said this week."),
    T("social_ideas", "Weekly social post ideas", "scheduled", "business", ("pain:social", "role:creator"),
      ("web_search", "model"), "runs", 2, setup=(DAY,), brief="This week's post ideas."),
    T("pet_care", "Pet care reminders (vet, food, flea treatment)", "repetitive", "personal",
      ("pain:pet_care", "role:pet_owner"), ("reminders", "calendar"), "reminds", 2,
      setup=(setup_q("pets", "Which pets?", [opt("cat", "Cat"), opt("dog", "Dog"), opt("bird", "Bird"),
                                            opt("fish", "Fish")], kind="multi"),),
      brief="Pet care due soon."),
    T("birthdays", "Birthdays and important dates", "repetitive", "personal", ("pain:dates",),
      ("contacts", "reminders"), "reminds", 2, brief="Birthdays and dates coming up."),
    T("reading_digest", "Save links now, get a weekly reading digest", "scheduled", "personal", ("pain:links",),
      ("page_fetch", "model"), "runs", 2, setup=(DAY,), brief="Your weekly reading digest."),
    T("journal", "Evening journal prompt and weekly reflection", "scheduled", "personal", ("pain:journal",),
      ("memory", "model"), "runs", 2, setup=(TIME,), brief="Tonight's journal prompt."),
    T("grocery_list", "Grocery and shopping list from what I mention", "repetitive", "home", ("pain:groceries",),
      ("memory", "tasks"), "reads", 2, brief="Your shopping list so far."),
    T("chores_plan", "Weekly chores plan", "scheduled", "home", ("pain:chores",), ("calendar", "tasks"), "runs", 2,
      setup=(DAY,), brief="This week's chores."),
    T("workout_plan", "Workout plan with daily check-in", "repetitive", "fitness", ("pain:workouts",),
      ("reminders", "tasks", "model"), "reminds", 2, setup=(TIME,), brief="Today's workout."),
    T("meal_plan", "Weekly meal plan", "scheduled", "fitness", ("pain:meals",), ("web_search", "model"), "runs", 2,
      setup=(DAY,), brief="This week's meals."),
    T("study_quiz", "Daily study quiz from my notes", "scheduled", "learning", ("pain:quiz", "pain:studying"),
      ("files", "model"), "runs", 2, setup=(TIME,), brief="Today's quiz from your notes."),
    T("devotional", "Daily devotional or prayer time", "scheduled", "faith", ("pain:devotion",),
      ("reminders", "model"), "runs", 2, setup=(TIME,), brief="Today's devotional."),
)
BY_ID = {t.id: t for t in CATALOG}


# ---- answers -> tags -> ranked cards ---------------------------------------
def _ids(answers: dict[str, Any], key: str) -> list[str]:
    v = answers.get(key) or {}
    if isinstance(v, dict):
        return list(v.get("picked") or [])
    return list(v) if isinstance(v, list) else [v]


def tags_for(answers: dict[str, Any]) -> set[str]:
    tags = {f"role:{r}" for r in _ids(answers, "role")}
    if "yes" in _ids(answers, "founder_codes"):
        tags.add("founder:codes")
    if "yes" in _ids(answers, "shop_expires"):
        tags.add("shop:expires")
    cats = _ids(answers, "categories")
    tags |= {f"cat:{c}" for c in cats}
    for key in answers:
        if key.startswith("pains_"):
            tags |= {f"pain:{p}" for p in _ids(answers, key)}
    tags |= {f"tool:{t}" for t in _ids(answers, "tools")}
    tags |= {f"phone:{p}" for p in _ids(answers, "phone")}
    return tags


def card(t: Template, tags: set[str], *, preview: bool) -> dict[str, Any]:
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
    score = sum(3 if m.startswith("pain:") else 2 if m.startswith(("role:", "founder:", "shop:", "tool:")) else 1
                for m in matched)
    if f"cat:{t.category}" in tags:
        score += 1
    why_missing = ""
    if missing:
        score -= 5
        names = " or ".join(n.name for n in CAPABILITIES[missing[0]])
        why_missing = f"Needs {names}, which you didn't say you use."
    live = t.phase <= CURRENT_PHASE
    return {
        "id": t.id, "name": t.name, "kind": t.kind, "category": t.category, "acts": t.acts,
        "acts_text": ACTS_TEXT[t.acts], "tools": tools, "missing": why_missing, "plan": t.plan,
        "locked": t.plan != "free", "live": live, "available_from": "Now" if live else PHASES[t.phase],
        "preview": preview and not live, "setup": list(t.setup), "reaches_others": t.reaches_others,
        "score": score, "matched": matched,
    }


def recommend(answers: dict[str, Any], *, preview: bool) -> dict[str, Any]:
    """Step 6: ranked task cards. Real free accounts see only live tasks; test accounts also see
    the rest of the catalogue as a preview, labelled with when each goes live."""
    tags = tags_for(answers)
    cards = [card(t, tags, preview=preview) for t in CATALOG if preview or t.phase <= CURRENT_PHASE]
    cards.sort(key=lambda c: (-c["score"], c["name"]))
    # Suggested: matched something the person said (a pain, role or tool). The rest: "More tasks".
    suggested = [c for c in cards if c["matched"] and c["score"] > 0]
    others = [c for c in cards if c not in suggested]
    return {"tags": sorted(tags), "suggested": suggested, "more": others}


# ---- goal: typed in, filed by category ---------------------------------------
GOAL_TASKS: dict[str, tuple[str, ...]] = {
    "work": ("Weekly milestones", "Focus blocks", "Progress from commits and pull requests", "Friday progress note"),
    "business": ("Weekly outreach list", "Follow-up drafts", "Pipeline review"),
    "fitness": ("Training plan", "Workout reminders", "Weekly progress check"),
    "learning": ("Study plan", "Daily quiz", "Weekly mock exam"),
    "home": ("Checklist with deadlines", "Reminders"),
    "faith": ("Daily reading plan and reminder",),
    "creative": ("Weekly topic ideas", "Outline drafts", "Publishing schedule"),
    "personal": ("Weekly milestones", "Check-in reminders"),
}
GOAL_WORDS = {
    "fitness": ("run", "km", "gym", "weight", "fit", "workout", "marathon"),
    "learning": ("pass", "exam", "certification", "learn", "course", "study", "degree"),
    "faith": ("bible", "quran", "pray", "church", "mosque", "devotion"),
    "creative": ("blog", "post", "write", "publish", "book", "video", "podcast", "design"),
    "home": ("move", "house", "renovate", "kitchen", "garden"),
    "business": ("customer", "sales", "revenue", "paying", "clients", "shop", "store", "raise", "investors"),
    "work": ("launch", "ship", "demo", "release", "project", "promotion", "app"),
}


class GoalPlan(BaseModel):
    category: str = Field(description="One of: work, business, fitness, learning, home, faith, creative, personal, "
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
                system=("You file a person's goal for Autopilot, a personal assistant. Pick a category and break the "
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


# ---- finishing: plan check, store, brief preview ------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS onboarding (
  id INTEGER PRIMARY KEY CHECK (id = 1), answers TEXT NOT NULL, tags TEXT NOT NULL,
  preferences TEXT NOT NULL, goal TEXT, finished_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS active_tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, template_id TEXT NOT NULL, settings TEXT NOT NULL,
  tools TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL);
"""


class OnboardingError(ValueError):
    pass


def finish(conn: sqlite3.Connection, answers: dict[str, Any], picks: list[dict[str, Any]],
           goal: dict[str, str] | None, plan: Plan, *, preview: bool, client: Any = None,
           now: datetime | None = None) -> dict[str, Any]:
    """The assignment service: checks the plan, then activates the picked tasks."""
    now = now or utcnow()
    ids = [p.get("id") for p in picks]
    if len(set(ids)) != len(ids):
        raise OnboardingError("Each task can only be picked once.")
    if not picks:
        raise OnboardingError("Pick at least one task.")
    if plan.tasks is not None and len(picks) > plan.tasks:
        raise LimitReached(f"Your plan includes {plan.tasks} tasks.")
    goal = goal if goal and (goal.get("goal") or "").strip() else None
    if goal and plan.goals is not None and plan.goals < 1:
        raise LimitReached("Your plan doesn't include goals.")
    tags = tags_for(answers)
    chosen = []
    for p in picks:
        t = BY_ID.get(p.get("id", ""))
        if t is None:
            raise OnboardingError("That task isn't in the catalogue.")
        if t.plan != "free" and plan.name == "free":
            raise LimitReached(f"\"{t.name}\" needs a paid plan.")
        if t.phase > CURRENT_PHASE and not preview:
            raise OnboardingError(f"\"{t.name}\" isn't available yet.")
        chosen.append((t, p.get("settings") or {}, card(t, tags, preview=preview)["tools"]))

    goal_out = None
    if goal:
        gp, made_by = plan_goal(goal, plan, client)
        goal_out = {**goal, **gp.model_dump(), "made_by": made_by}

    prefs = {k: answers.get(k) for k in ("never_touch", "language", "tone", "pushiness", "wake", "sleep",
                                         "brief_time")}
    conn.executescript(SCHEMA)
    with conn:
        conn.execute("UPDATE active_tasks SET status='replaced' WHERE status='active'")
        conn.execute("INSERT OR REPLACE INTO onboarding (id, answers, tags, preferences, goal, finished_at) "
                     "VALUES (1,?,?,?,?,?)", (json.dumps(answers), json.dumps(sorted(tags)), json.dumps(prefs),
                                              json.dumps(goal_out) if goal_out else None, now.isoformat()))
        for t, settings, tools in chosen:
            conn.execute("INSERT INTO active_tasks (template_id, settings, tools, created_at) VALUES (?,?,?,?)",
                         (t.id, json.dumps(settings), json.dumps(tools), now.isoformat()))
    return state(conn, now=now)  # type: ignore[return-value]


def _first(answers: dict[str, Any], key: str, default: str) -> str:
    ids = _ids(answers, key)
    return ids[0] if ids else default


def brief_preview(answers: dict[str, Any], tasks: list[dict[str, Any]], goal: dict[str, Any] | None,
                  now: datetime) -> dict[str, Any]:
    tomorrow = now + timedelta(days=1)
    brief_time = _first(answers, "brief_time", "07:00")
    label = next((o["label"] for o in TIMES if o["id"] == brief_time), brief_time)
    lines = [{"task": t["name"], "line": BY_ID[t["template_id"]].brief} for t in tasks]
    if goal:
        lines.insert(0, {"task": f"Goal: {goal['goal']}",
                         "line": f"First step this week: {goal['tasks'][0]}." if goal.get("tasks") else ""})
    lines.append({"task": "Reminders", "line": "Anything you asked to be reminded about today."})
    return {"title": f"Good morning. Here's your brief for {tomorrow.strftime('%A %-d %B')}",
            "arrives": f"Arrives at {label}", "lines": lines,
            "wrap_up": "Your evening wrap-up comes before you sleep."}


def state(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, Any] | None:
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT answers, tags, preferences, goal, finished_at FROM onboarding WHERE id=1").fetchone()
    if row is None:
        return None
    answers = json.loads(row[0])
    tasks = []
    for tid, settings, tools in conn.execute(
            "SELECT template_id, settings, tools FROM active_tasks WHERE status='active' ORDER BY id"):
        t = BY_ID.get(tid)
        if t:
            tasks.append({"template_id": tid, "name": t.name, "kind": t.kind, "acts": t.acts,
                          "acts_text": ACTS_TEXT[t.acts], "settings": json.loads(settings),
                          "tools": json.loads(tools), "try_it": t.try_it})
    goal = json.loads(row[3]) if row[3] else None
    return {"answers": answers, "tags": json.loads(row[1]), "preferences": json.loads(row[2]), "goal": goal,
            "tasks": tasks, "finished_at": row[4],
            "brief": brief_preview(answers, tasks, goal, now or utcnow())}


def needs_sign_in(tool_name: str) -> bool:
    """Step 8 connects only outside apps; built-in tools, the model and phone features need no sign-in."""
    return not any(w in tool_name for w in ("built in", "Claude", "push", "Files you", "Page fetcher", "Brave",
                                            "Share or paste", "phone's"))

