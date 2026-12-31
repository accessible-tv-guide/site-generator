// Builds the favourites page from channels.json, wording.json and the JSON of
// each favourite. The result is the same as the other listing pages: see
// listing.html.j2 and shared.j2. A test compares them.
"use strict";

(async () => {
  const main = document.querySelector("main");
  const status = document.getElementById("status");
  const audioDescribed = main.querySelector("[data-audio-described]") !== null;
  const show = (id) => { document.getElementById(id).hidden = false; };

  const fill = (text, values) =>
    text.replace(/\{(\w+)\}/g, (place, name) => (name in values ? values[name] : place));

  const names = (items) =>
    items.length > 1 ? items.slice(0, -1).join(", ") + " and " + items[items.length - 1] : items[0];

  const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();

  // Dates and times are read from the text, which is in UK time, so the time
  // zone of the device makes no difference.
  const dayOf = (time) => time.slice(0, 10);

  function clock(time) {
    const hour = Number(time.slice(11, 13));
    return (hour % 12 || 12) + time.slice(13, 16) + (hour < 12 ? "AM" : "PM");
  }

  function longDate(day) {
    const parts = {};
    const format = new Intl.DateTimeFormat("en-GB", {
      weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
    });
    for (const part of format.formatToParts(new Date(day + "T00:00:00Z"))) {
      parts[part.type] = part.value;
    }
    return `${parts.weekday} ${parts.day} ${parts.month} ${parts.year}`;
  }

  function dayAfter(day) {
    const date = new Date(day + "T00:00:00Z");
    date.setUTCDate(date.getUTCDate() + 1);
    return date.toISOString().slice(0, 10);
  }

  // Written like the times in the JSON, so that dayOf and clock can read it.
  function inUK(moment) {
    const parts = {};
    const format = new Intl.DateTimeFormat("en-GB", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Europe/London",
    });
    for (const part of format.formatToParts(moment)) parts[part.type] = part.value;
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  }

  async function load(path) {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`${path}: ${response.status}`);
    return response.json();
  }

  function element(tag, className, text) {
    const made = document.createElement(tag);
    if (className) made.className = className;
    if (text !== undefined) made.textContent = text;
    return made;
  }

  function build(wording, channels, feeds) {
    const page = document.createDocumentFragment();
    const now = new Date();
    const today = dayOf(inUK(now));

    const heading = (day) => {
      const name = { [today]: wording.today, [dayAfter(today)]: wording.tomorrow }[day];
      return name ? fill(wording.day_with_name, { name, date: longDate(day) }) : longDate(day);
    };

    const services = (programme, value, text) => {
      const found = Object.keys(wording.services).filter((key) => programme[key] === value);
      return found.length
        ? fill(text, { services: capitalize(names(found.map((key) => wording.services[key]))) })
        : "";
    };

    // The name of the channel is only given where there is no heading with it.
    const item = (programme, day, name) => {
      const made = element("li");
      const time = clock(programme.start);
      const start = dayOf(programme.start) < day ? fill(wording.the_day_before, { time }) : time;
      made.append(
        element("p", "programme", `${name ? name + ", " : ""}${start}: ${programme.title} `),
        element("p", "", programme.description || wording.no_description),
      );
      const available = services(programme, true, wording.available);
      const notKnown = services(programme, null, wording.not_known);
      if (available) made.append(element("p", "available", available));
      if (notKnown) made.append(element("p", "not_known", notKnown));
      return made;
    };

    const button = (channel) => {
      const made = element("button", "favourite", fill(wording.add_favourite, channel));
      made.type = "button";
      made.dataset.channel = channel.id;
      made.dataset.remove = fill(wording.remove_favourite, channel);
      const actions = element("div", "actions");
      actions.append(made);
      return actions;
    };

    const programmesOn = (feed, day) => {
      const section = feed.sections.find((other) => other.date === day);
      const programmes = section ? section.programmes : [];
      return audioDescribed ? programmes.filter((p) => p.audio_description === true) : programmes;
    };

    const nothing = audioDescribed ? wording.no_programmes_audio_described : wording.no_programmes;

    // Programmes that cross midnight are on both days, so today has all of them.
    const isOn = (programme) =>
      Date.parse(programme.start) <= now && now < Date.parse(programme.stop);

    let days = [...new Set(feeds.flatMap((feed) => feed.sections.map((s) => s.date)))].sort();
    // Just after midnight the site may still be yesterday's. If the whole site
    // is old, old listings with their dates are better than none.
    const current = days.filter((day) => day >= today);
    if (current.length) days = current;

    for (const day of days) {
      const section = element("section");
      section.append(element("h2", "group", heading(day)));
      channels.forEach((channel, index) => {
        const programmes = programmesOn(feeds[index], day);
        section.append(element("h3", "", channel.name), button(channel));
        if (programmes.length) {
          const list = element("ul");
          list.setAttribute("role", "list");
          list.append(...programmes.map((programme) => item(programme, day)));
          section.append(list);
        } else {
          section.append(element("p", "nothing", nothing));
        }
      });
      page.append(section);
    }

    // Left out if the listings do not cover today, or if the browser kept a file
    // from before there were stop times: "No programmes listed" would be wrong.
    const onNow = document.getElementById("on-now");
    const hasStops = feeds.every((feed) =>
      programmesOn(feed, today).every((programme) => programme.stop));
    if (days.includes(today) && hasStops) {
      const about = onNow.querySelector("p");
      about.textContent = fill(about.textContent, { time: clock(inUK(now)) });
      // One list, not a heading for each channel, as there is only one thing on each.
      const list = onNow.querySelector("ul");
      channels.forEach((channel, index) => {
        const programmes = programmesOn(feeds[index], today).filter(isOn);
        list.append(...programmes.map((programme) => item(programme, today, channel.name)));
        if (!programmes.length) {
          const made = element("li");
          made.append(element("p", "programme", `${channel.name}: ${nothing}`));
          list.append(made);
        }
      });
      onNow.hidden = false;
    }

    const unknown = channels.filter((channel, index) =>
      feeds[index].sections.some((section) =>
        days.includes(section.date) && section.programmes.some((p) => p.audio_description === null)));
    const note = audioDescribed && unknown.length
      ? fill(wording.not_listed, { channels: names(unknown.map((channel) => channel.name)) }) : "";
    return { page, note };
  }

  if (!favourites.available()) {
    status.textContent = status.dataset.blocked;
    return;
  }

  const saved = favourites.list();
  // Coming back to a page the browser kept, after changing favourites elsewhere.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && favourites.list().join() !== saved.join()) location.reload();
  });

  if (!saved.length) {
    status.hidden = true;
    show("empty");
    if (favourites.isWebKit) show("deleted");
    return;
  }

  status.textContent = status.dataset.loading;
  show("switch");
  try {
    const [wording, guide] = await Promise.all([load("wording.json"), load("channels.json")]);
    const known = new Set(guide.map((channel) => channel.id));
    const inGuide = guide.filter((channel) => saved.includes(channel.id)); // in the guide's order
    const wanted = inGuide.filter((channel) => !audioDescribed || channel.type === "tv");

    const results = await Promise.all(wanted.map((channel) =>
      load(channel.path + ".json").catch(() => null)));
    const loaded = wanted.filter((channel, index) => results[index]);
    const feeds = results.filter(Boolean);
    const failed = wanted.filter((channel, index) => !results[index]);

    const messages = document.getElementById("messages");
    const say = (text) => messages.append(element("p", "message", text));

    if (feeds.length) {
      const { page, note } = build(wording, loaded, feeds);
      if (note) say(note);
      document.getElementById("listings").append(page);
      favourites.showButtons();
      const updated = feeds[0].updated;
      status.textContent = fill(wording.last_updated,
        { date: longDate(dayOf(updated)), time: clock(updated) });
    } else {
      status.textContent = failed.length ? status.dataset.notLoaded : "";
      if (!failed.length && inGuide.length) say(wording.favourites_only_radio);
    }
    if (feeds.length && failed.length) {
      say(fill(wording.channels_not_loaded, { channels: names(failed.map((c) => c.name)) }));
    }
    if (saved.some((id) => !known.has(id))) {
      say(wording.favourites_not_in_guide);
      const forget = element("button", "", wording.forget_not_in_guide);
      forget.type = "button";
      forget.addEventListener("click", () => {
        favourites.save((ids) => ids.filter((id) => known.has(id)));
        location.reload();
      });
      messages.append(forget);
    }
  } catch (error) {
    status.textContent = status.dataset.notLoaded;
  }
})();
