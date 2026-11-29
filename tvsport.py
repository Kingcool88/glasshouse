"""
tvsport.py - Sportmeny på TV:n från tvmatchen.nu (AppDaemon)

Hämtar dagens sändningar från tvmatchen.nu var tionde minut och behåller dem
som går på en kanal i Formulerns favoritlista. Eventet `tvsport_menu`
(scriptet "Sportmeny", t.ex. i Glasshouse HA-bar) öppnar en meny på TV:n via
Glasshouse fråga-dialog: först sport, sedan sändning. Valet skickas till
Glasshouse som `command/stbChannel`, och TV:n knappar in kanalnumret på
Formulern via Magic Remote.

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
PAGE = 7          # rader per sida; den åttonde blir "Fler"
LIVE_HOURS = 3    # en sändning som började för högst så här länge sedan räknas som pågående


class TvSport(hass.Hass):

    def initialize(self):
        self.prefix = self.args.get("topic_prefix", "lgtv")
        self.input = self.args.get("input", "HDMI_1")
        self.channels = {str(k): int(v) for k, v in (self.args.get("channels") or {}).items()}
        self.answer_entity = self.args.get("answer_entity", "event.lg_tv_question_answer")
        self.items = []
        self.menu = None
        self.listen_event(self.open_menu, "tvsport_menu")
        self.listen_state(self.on_answer, self.answer_entity, attribute="all")
        self.run_every(self.refresh, "now", 600)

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
            # Den första kanalen i favoritlistan, i tvmatchens ordning.
            best = None
            for c in f.get("channels") or []:
                name = c.get("name") or ""
                if name in self.channels:
                    best = (name, self.channels[name])
                    break
            if not best:
                continue
            try:
                start = datetime.datetime.fromisoformat(f["date"].replace("Z", "+00:00")).astimezone(TZ)
            except Exception:  # noqa: BLE001
                continue
            if start < now - datetime.timedelta(hours=LIVE_HOURS):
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
                "time": start.strftime("%H:%M"),
                "sport": f.get("sport") or "Övrigt",
                "league": f.get("league") or "",
                "title": title,
                "channel": best[0],
                "number": best[1],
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

    # ---- menyn ----

    def live(self):
        now = datetime.datetime.now(TZ)
        return [i for i in self.items if datetime.datetime.fromisoformat(i["start"]) <= now]

    def open_menu(self, event_name, data, kwargs):
        if not self.items:
            self.refresh({})
        self.menu = {"level": "sports", "page": 0}
        self.show()

    def show(self):
        m = self.menu
        if m["level"] == "sports":
            rows = []
            live = self.live()
            if live:
                rows.append({"id": "live", "label": "Pågår nu", "detail": "%d st" % len(live)})
            sports = []
            for i in self.items:
                if i["sport"] not in sports:
                    sports.append(i["sport"])
            for idx, s in enumerate(sports):
                n = len([i for i in self.items if i["sport"] == s])
                first = next(i for i in self.items if i["sport"] == s)
                rows.append({"id": "s%d" % idx, "label": s, "detail": "%d st, från %s" % (n, first["time"])})
            m["sports"] = sports
            title = "Sport på TV idag"
            if not rows:
                return self.ask("Sport på TV idag", "Inget på dina kanaler just nu.", [{"id": "ok", "label": "OK"}], False)
        else:
            if m["sport"] == "live":
                chosen = self.live()
                title = "Pågår nu"
            else:
                chosen = [i for i in self.items if i["sport"] == m["sport"]]
                title = m["sport"]
            rows = [{"id": "f" + i["id"], "label": "%s %s" % (i["time"], i["title"]), "detail": i["channel"]} for i in chosen]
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
        if choice.startswith("f"):
            item = next((i for i in self.items if i["id"] == choice[1:]), None)
            self.menu = None
            if item:
                self.tune(item)

    def tune(self, item):
        payload = {"channel": item["number"], "input": self.input, "name": item["channel"]}
        self.log("Byter till %s (%d) för %s" % (item["channel"], item["number"], item["title"]))
        self.call_service("mqtt/publish", topic="%s/command/stbChannel" % self.prefix, payload=json.dumps(payload, ensure_ascii=False))
