"""
tvsport.py - Sporttablå på TV:n från tvmatchen.nu (AppDaemon)

Hämtar dagens sändningar från tvmatchen.nu var tionde minut. Eventet
`tvsport_menu` (scriptet "Sportmeny", t.ex. i Glasshouse HA-bar) öppnar
tablån på TV:n via Glasshouse fråga-dialog: först "Pågår nu" och dagens
sporter, sedan sändningarna med tid och kanal. Sändningar som är slut döljs,
efter en ungefärlig längd per sport. Tablån är bara att titta på: ett val
byter inte kanal.

Dagens sändningar syns också i sensor.tv_sport_idag.
"""
import datetime
import json
import urllib.request
from zoneinfo import ZoneInfo

import appdaemon.plugins.hass.hassapi as hass

API = "https://www.tvmatchen.nu/api/fixtures/bydate?day={day}&dayBreakHour=5&tz=Europe%2FStockholm"
TZ = ZoneInfo("Europe/Stockholm")
ASK_ID = "tvsport"
PAGE = 7  # rader per sida; den åttonde blir "Fler"

# Ungefärlig längd per sport i timmar, för att dölja det som är slut.
# tvmatchen anger bara starttid.
DURATION = {
    "Fotboll": 2.0,
    "Ishockey": 2.5,
    "Bandy": 2.0,
    "Basket": 2.5,
    "Handboll": 1.75,
    "Innebandy": 2.0,
    "Amerikansk fotboll": 3.5,
    "Motor": 3.0,
    "Golf": 6.0,
    "Tennis": 3.0,
    "Vinterstudio": 2.0,
    "Cykel": 4.0,
    "Dart": 4.0,
    "Snooker": 4.0,
    "Trav": 3.0,
    "Ridsport": 3.0,
}
DEFAULT_DURATION = 2.0

# Tjänster som tvmatchen listar men som inte är en kanal att titta på.
NOT_CHANNELS = {"DBET", "Allente"}


def channel_label(name):
    """ "Viaplay SE" -> "Viaplay", "HBO Max (SE)" -> "HBO Max", "DAZN Sverige" -> "DAZN"."""
    for suffix in (" (SE)", " SE", " Sverige"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


class TvSport(hass.Hass):

    def initialize(self):
        self.prefix = self.args.get("topic_prefix", "lgtv")
        # Kanaler i Formulerns favoriter: visas först när en sändning går på flera.
        self.favourites = set(str(k) for k in (self.args.get("channels") or {}))
        self.answer_entity = self.args.get("answer_entity", "event.lg_tv_question_answer")
        self.items = []
        self.menu = None
        self.listen_event(self.open_menu, "tvsport_menu")
        self.listen_state(self.on_answer, self.answer_entity, attribute="all")
        # run_every med "now" kör första gången först efter ett intervall.
        self.run_in(self.refresh, 5)
        self.run_every(self.refresh, "now+600", 600)

    # ---- tvmatchen ----

    def fetch(self, day):
        req = urllib.request.Request(API.format(day=day), headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
            "Accept": "application/json",
            "Referer": "https://www.tvmatchen.nu/",
        })
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
        out = []
        for d in data if isinstance(data, list) else [data]:
            for key in ("oldFixtures", "newFixtures", "fixtures"):
                out.extend(d.get(key) or [])
        return out

    def pick_channel(self, channels):
        names = [c.get("name") or "" for c in channels or []]
        names = [n for n in names if n and n not in NOT_CHANNELS]
        if not names:
            return ""
        for n in names:
            if n in self.favourites:
                return n
        return channel_label(names[0])

    def refresh(self, kwargs):
        now = datetime.datetime.now(TZ)
        tv_day = (now - datetime.timedelta(hours=5)).date()
        try:
            fixtures = self.fetch(tv_day.isoformat())
        except Exception as e:  # noqa: BLE001 - nätet eller sidan; försök igen om tio minuter
            self.log("Kunde inte hämta tvmatchen: %s" % e, level="WARNING")
            return
        items = []
        seen = set()
        for f in fixtures:
            fid = f.get("fixture_id")
            if fid in seen:
                continue
            seen.add(fid)
            channel = self.pick_channel(f.get("channels"))
            if not channel:
                continue
            try:
                start = datetime.datetime.fromisoformat(f["date"].replace("Z", "+00:00")).astimezone(TZ)
            except Exception:  # noqa: BLE001
                continue
            sport = f.get("sport") or "Övrigt"
            end = start + datetime.timedelta(hours=DURATION.get(sport, DEFAULT_DURATION))
            if end <= now:
                continue
            if f.get("home_team") and f.get("visiting_team"):
                title = "%s – %s" % (f["home_team"], f["visiting_team"])
            else:
                # Utan lag: grenen först, "Längdskidor: 20 km Fristil, Masstart (Herr)".
                title = f.get("title") or ""
                league = (f.get("league") or "").replace(" Världscupen", "").strip()
                if league and league.lower() not in title.lower():
                    title = "%s: %s" % (league, title)
            items.append({
                "id": str(fid),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "time": start.strftime("%H:%M"),
                "sport": sport,
                "league": f.get("league") or "",
                "title": title,
                "channel": channel,
            })
        items.sort(key=lambda i: i["start"])
        self.items = items
        self.set_state("sensor.tv_sport_idag", state=len(items), attributes={
            "friendly_name": "Sport på TV idag",
            "icon": "mdi:television-classic",
            "unit_of_measurement": "sändningar",
            "updated": now.isoformat(),
            "broadcasts": items,
        })

    # ---- tablån ----

    def current(self):
        """Sändningar som inte är slut, räknat nu (listan hämtas bara var tionde minut)."""
        now = datetime.datetime.now(TZ)
        return [i for i in self.items if datetime.datetime.fromisoformat(i["end"]) > now]

    def live(self, items):
        now = datetime.datetime.now(TZ)
        return [i for i in items if datetime.datetime.fromisoformat(i["start"]) <= now]

    def open_menu(self, event_name, data, kwargs):
        if not self.items:
            self.refresh({})
        self.menu = {"level": "sports", "page": 0}
        self.show()

    def show(self):
        m = self.menu
        items = self.current()
        if m["level"] == "sports":
            if not items:
                self.menu = None
                return self.ask("Sport på TV idag", "Inget mer på TV i dag.", [{"id": "ok", "label": "OK"}], False)
            rows = []
            live = self.live(items)
            if live:
                rows.append({"id": "live", "label": "Pågår nu", "detail": "%d st" % len(live)})
            sports = []
            for i in items:
                if i["sport"] not in sports:
                    sports.append(i["sport"])
            for idx, s in enumerate(sports):
                mine = [i for i in items if i["sport"] == s]
                rows.append({"id": "s%d" % idx, "label": s, "detail": "%d st, från %s" % (len(mine), mine[0]["time"])})
            m["sports"] = sports
            title = "Sport på TV idag"
        else:
            if m["sport"] == "live":
                chosen = self.live(items)
                title = "Pågår nu"
            else:
                chosen = [i for i in items if i["sport"] == m["sport"]]
                title = m["sport"]
            rows = [{"id": "f" + i["id"], "label": "%s %s" % (i["time"], i["title"]), "detail": i["channel"]} for i in chosen]
            if not rows:
                m.update(level="sports", page=0)
                return self.show()
        pages = max(1, (len(rows) + PAGE - 1) // PAGE)
        page = m["page"] % pages
        shown = rows[page * PAGE:(page + 1) * PAGE]
        if pages > 1:
            shown.append({"id": "more", "label": "Fler ›", "detail": "sida %d av %d" % (page + 1, pages)})
        self.ask(title, "", shown, True)

    def ask(self, title, message, options, as_list):
        q = {"id": ASK_ID, "title": title, "message": message, "options": options, "timeout": 60}
        if as_list:
            q["layout"] = "list"
        self.call_service("mqtt/publish", topic="%s/command/ask" % self.prefix, payload=json.dumps(q, ensure_ascii=False))

    def on_answer(self, entity, attribute, old, new, kwargs):
        a = (new or {}).get("attributes") or {}
        if a.get("id") != ASK_ID or not self.menu:
            return
        if a.get("event_type") != "answer":
            self.menu = None
            return
        choice = a.get("choice") or ""
        m = self.menu
        if choice == "more":
            m["page"] += 1
            return self.show()
        if m["level"] == "sports":
            if choice == "live":
                m.update(level="list", sport="live", page=0)
            elif choice.startswith("s") and choice[1:].isdigit() and int(choice[1:]) < len(m.get("sports", [])):
                m.update(level="list", sport=m["sports"][int(choice[1:])], page=0)
            else:
                self.menu = None
                return
            return self.show()
        # En sändning vald: tablån är bara att titta på, så menyn stängs.
        self.menu = None
