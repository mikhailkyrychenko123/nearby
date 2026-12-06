const $ = id => document.getElementById(id);
const formData = form => Object.fromEntries(new FormData(form));
const notice = message => { $("notice").textContent = message; };
let me, recipient, conversation;
let giftActivity = [];
let giftCardsOnly = false;
let wishBrowseMode = false;
let dreamRequest = 0;
let catalogRequest = 0;
let messageCursor = null;
let pollingMessages = false;

function syncGiftAuthenticityWarning() {
  const role = $("gift-search").elements.role.value;
  $("gift-authenticity-warning").hidden = !["receive", "both"].includes(role);
}

$("gift-search").elements.role.addEventListener("change", syncGiftAuthenticityWarning);

async function api(path, body) {
  const response = await fetch("./api/" + path, body === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Please try again.");
  return result;
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function button(label, action, secondary = false) {
  const control = element("button", label, secondary ? "secondary" : "");
  control.type = "button";
  control.addEventListener("click", async () => {
    control.disabled = true;
    control.setAttribute("aria-busy", "true");
    notice("");
    try { await action(); } catch (error) { notice(error.message); }
    finally { control.disabled = false; control.removeAttribute("aria-busy"); }
  });
  return control;
}

function submit(id, action) {
  $(id).addEventListener("submit", async event => {
    event.preventDefault();
    const submitter = event.submitter;
    if (submitter) { submitter.disabled = true; submitter.setAttribute("aria-busy", "true"); }
    notice("");
    try { await action(event.currentTarget); } catch (error) { notice(error.message); }
    finally { if (submitter) { submitter.disabled = false; submitter.removeAttribute("aria-busy"); } }
  });
}

function panel(id) {
  document.querySelectorAll(".panel").forEach(section => { section.hidden = section.id !== id; });
  document.querySelectorAll("[data-panel]").forEach(tab => tab.setAttribute("aria-current", String(tab.dataset.panel === id)));
  if (id === "gifts") Promise.all([loadGifts(), loadWishList()]).catch(error => notice(error.message));
  if (id === "profile") loadGifts().catch(error => notice(error.message));
  if (id === "dreams") loadDreamDiary().catch(error => notice(error.message));
}

function resetPrivateUI() {
  $("quick-lists").hidden = true;
  $("vibkins").close();
  $("vibkins-list").replaceChildren();
  recipient = conversation = null;
  giftActivity = [];
  $("profile-gift-list").replaceChildren();
  $("profile-gift-activity").open = false;
  dreamRequest++;
  catalogRequest++;
  messageCursor = null;
  $("message-toasts").replaceChildren();
  for (const id of ["people", "demo-people", "offers", "photos", "gift-list", "gift-people", "wish-list", "chat-wishes", "chat-gifts", "dream-list", "dream-journal", "messages", "support-list"]) $(id).replaceChildren();
  $("wish-count").textContent = "";
  $("new-codes").value = "";
  $("dream-form").reset();
  $("dream-count").textContent = "0 / 400";
  $("browse").reset();
  $("support-compose").reset();
  $("support-compose").hidden = true;
}

async function start() {
  me = await api("me");
  $("chat-photo-preference").elements.enabled.checked = me.chat_photos;
  $("auth").hidden = true;
  $("member").hidden = false;
  $("quick-lists").hidden = false;
  const previous = $("occasion").value;
  $("occasion").replaceChildren(...Object.entries(me.occasion_groups || {"Occasions": me.occasions}).map(([label, values]) => {
    const group = document.createElement("optgroup");
    group.label = label;
    group.append(...values.map(value => new Option(value, value)));
    return group;
  }));
  if (me.occasions.includes(previous)) $("occasion").value = previous;
  $("member-code").textContent = `${me.name} · Member code: ${me.id}`;
  $("gift-search").elements.role.value = me.gift_role;
  syncGiftAuthenticityWarning();
  renderPhotos();
  loadWishList().catch(error => notice(error.message));
  loadGifts().catch(error => notice(error.message));
  panel(me.photos.length === 10 ? "discover" : "profile");
  const active = me;
  api("catalog-countries").then(countries => {
    if (active !== me) return;
    $("catalog-country").replaceChildren(...(countries.length ? [new Option("All countries", "all"), ...countries.map(country => new Option(country.name, country.code))]
      : [new Option("No countries available", "")]));
    if (countries.length) loadCatalogOffers().catch(error => { $("offers").textContent = error.message; });
  }).catch(error => { if (active === me) notice(error.message); });
  api("demo-people").then(people => showPeople("demo-people", people, "No companions available.")).catch(() => {});
  pollMessages();
}

function photo(owner, index, label) {
  const img = element("img");
  img.src = `./api/photo/${encodeURIComponent(owner)}/${index}`;
  img.alt = label;
  return img;
}

function portraitFor(person) {
  if (!person.bot) return photo(person.id, 0, "");
  const portrait = element("span", "", "bot-portrait");
  const group = person.group === "men" ? "men" : "women";
  const rows = group === "men" ? 2 : 3;
  portrait.style.backgroundImage = `url(./bot-${group}.png)`;
  portrait.style.backgroundSize = `500% ${rows * 100}%`;
  portrait.style.backgroundPosition = `${person.slot % 5 * 25}% ${Math.floor(person.slot / 5) * 100 / (rows - 1)}%`;
  return portrait;
}

function showMessageToast(person, preview) {
  const list = $("message-toasts");
  const chat = $("chat");
  (chat.open ? chat : document.querySelector("main")).append(list);
  const existing = Array.from(list.children).find(item => item.dataset.sender === person.id);
  existing?.remove();
  const toast = element("article", "", "message-toast");
  toast.dataset.sender = person.id;
  const avatar = element("div", "", "message-toast-avatar");
  avatar.append(portraitFor(person));
  const copy = element("div", "", "message-toast-copy");
  copy.append(element("strong", person.name), element("p", preview));
  const open = button("Open chat", async () => {
    toast.remove();
    await openChat(person);
  });
  const close = button("×", () => toast.remove(), true);
  close.setAttribute("aria-label", "Dismiss message notification");
  toast.append(avatar, copy, open, close);
  list.prepend(toast);
  if (list.children.length > 3) list.lastElementChild.remove();
}

async function pollMessages() {
  if (!me || pollingMessages || document.hidden) return;
  const active = me;
  pollingMessages = true;
  try {
    const result = await api("incoming" + (messageCursor === null ? "" : "?after=" + messageCursor));
    if (me !== active) return;
    messageCursor = result.cursor;
    let refreshChat = false;
    for (const {person, preview} of result.messages) {
      if ($("chat").open && conversation?.id === person.id) refreshChat = true;
      else showMessageToast(person, preview);
    }
    if (refreshChat) await loadChat();
  } catch {
    // Wait for the next poll if the connection drops.
  } finally {
    pollingMessages = false;
  }
}

window.setInterval(pollMessages, 5000);
window.setInterval(() => {
  if (conversation && !conversation.bot && $("chat").open) loadChat().catch(() => {});
}, 10000);
document.addEventListener("visibilitychange", pollMessages);

async function jpeg(file) {
  if (!file || file.size > 2_000_000 || !file.type.startsWith("image/")) throw new Error("Choose an image up to 2 MB.");
  const picture = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  const ratio = Math.min(1, 1000 / Math.max(picture.width, picture.height));
  canvas.width = Math.max(1, Math.round(picture.width * ratio));
  canvas.height = Math.max(1, Math.round(picture.height * ratio));
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  for (const quality of [.84, .72, .6, .48]) {
    const data = canvas.toDataURL("image/jpeg", quality).split(",")[1];
    if (data && data.length <= 682_668) return data;
  }
  throw new Error("This photo is too detailed to compress. Try a smaller version.");
}

function renderPhotos() {
  const root = $("photos");
  root.replaceChildren();
  const savedSlots = [...new Set(me.photos)].filter(slot => Number.isInteger(slot) && slot >= 0 && slot < 10).sort((a, b) => a - b);
  $("photo-count").textContent = `${savedSlots.length} / 10`;

  function addPicker(slot, tile, labelText, exists) {
    const input = element("input");
    input.type = "file"; input.accept = "image/*"; input.id = `photo-${slot}`;
    input.className = "photo-input";
    input.setAttribute("aria-label", `${exists ? "Replace" : "Add"} photo ${slot + 1}`);
    const label = element("label", labelText, exists ? "photo-change" : "photo-add-control");
    label.htmlFor = input.id;
    if (!exists) {
      const plus = element("span", "+", "photo-add-plus");
      plus.setAttribute("aria-hidden", "true");
      label.prepend(plus);
    }
    input.addEventListener("change", async () => {
      if (!input.files?.[0]) return;
      input.disabled = true;
      tile.setAttribute("aria-busy", "true");
      tile.append(element("span", "Saving photo…", "loading-label"));
      try {
        await api("photo", {slot, data: await jpeg(input.files[0])});
        if (!exists) me.photos.push(slot);
        renderPhotos();
        notice(`${me.photos.length} of 10 photos saved.`);
      } catch (error) { notice(error.message); }
      finally { input.disabled = false; tile.removeAttribute("aria-busy"); tile.querySelector(".loading-label")?.remove(); }
    });
    label.append(input);
    tile.append(label);
  }

  for (const slot of savedSlots) {
    const tile = element("div", "", "tile profile-photo-tile");
    tile.append(photo(me.id, slot, `Your photo ${slot + 1}`));
    tile.append(element("span", `Photo ${slot + 1}`, "photo-caption"));
    addPicker(slot, tile, "Change", true);
    root.append(tile);
  }

  const nextSlot = Array.from({length: 10}, (_, slot) => slot).find(slot => !savedSlots.includes(slot));
  if (nextSlot !== undefined) {
    const tile = element("div", "", "photo-add-tile");
    addPicker(nextSlot, tile, savedSlots.length ? "Add another" : "Add a photo", false);
    root.append(tile);
  }
}

function carousel(root, slides, label) {
  const track = element("div", "", "nearby-slides");
  track.setAttribute("role", "region");
  track.setAttribute("aria-label", label);
  track.tabIndex = 0;
  track.append(...slides);
  root.replaceChildren(track);
  if (slides.length < 2) return;
  const navigation = element("div", "", "nearby-slide-nav");
  const current = element("span");
  current.setAttribute("aria-live", "polite");
  let index = 0;
  const previous = element("button", "←", "secondary"), next = element("button", "→", "secondary");
  previous.type = next.type = "button";
  previous.setAttribute("aria-label", `Previous ${label}`);
  next.setAttribute("aria-label", `Next ${label}`);
  function update() {
    index = Math.min(slides.length - 1, Math.round(track.scrollLeft / (track.clientWidth || 1)));
    previous.disabled = index === 0;
    next.disabled = index === slides.length - 1;
    current.textContent = `${index + 1} / ${slides.length}`;
  }
  previous.addEventListener("click", () => track.scrollTo({left: (index - 1) * track.clientWidth}));
  next.addEventListener("click", () => track.scrollTo({left: (index + 1) * track.clientWidth}));
  track.addEventListener("scroll", update, {passive: true});
  navigation.append(previous, current, next);
  root.append(navigation);
  update();
}

function showPeople(target, people, empty) {
  $(target).replaceChildren();
  if (!people.length) { $(target).textContent = empty; return; }
  const slides = [];
  for (const person of people) {
    const row = element("div", "", person.bot ? "person bot-person" : "person");
    let actionRow = null;
    const name = element("strong", person.name + (!person.bot && person.themes ? " · " + person.themes.join(", ") : ""));
    const badge = vibkinLink();
    badge.dataset.vibkinId = person.id;
    badge.hidden = !isVibkin(person.id);
    name.append(" ", badge);
    const chat = button("Chat", () => openChat(person), true);
    if (person.bot) {
      const identity = element("div", "", "person-identity");
      identity.append(portraitFor(person), name);
      actionRow = element("div", "", "person-actions");
      actionRow.append(chat);
      const send = button("Send gift", () => browseGiftsFor(person), true);
      send.dataset.giftRecipient = person.id;
      send.dataset.botRecipient = "true";
      updateGiftAction(send);
      actionRow.append(send);
      row.append(identity, actionRow);
    } else {
      row.append(portraitFor(person), name, chat);
      if (person.role !== "give") {
        const action = button("Send gift", () => browseGiftsFor(person));
        action.dataset.giftRecipient = person.id;
        updateGiftAction(action);
        row.append(action);
      }
    }
    if (person.test_gift) {
      const debug = button("Test gift", async () => {
        await api("test-gift", {recipient: person.id});
        await openChat(person);
      }, true);
      debug.classList.add("debug-test-gift");
      row.append(debug);
    }
    if (person.demo_dreams?.length) {
      const dreams = element("details", "", "demo-dreams");
      dreams.append(element("summary", "My dreams"), ...person.demo_dreams.map(story => element("p", story)));
      row.append(dreams);
    }
    if (person.matched_dream) row.append(element("small", "Matched with your dream: “" + person.matched_dream + "”", "dream-match-context"));
    slides.push(row);
  }
  carousel($(target), slides, "profiles");
}

function offerPhoto(offer) {
  const frame = element("div", "", "offer-photo");
  const fallback = element("p", "No photo from this retailer", "offer-placeholder");
  frame.append(fallback);
  if (!/^https:\/\//i.test(offer.image_url || "")) return frame;
  const img = element("img");
  img.alt = "";
  img.loading = "lazy";
  img.decoding = "async";
  let triedThumbnail = false;
  img.addEventListener("load", () => { frame.classList.add("is-ready"); fallback.hidden = true; });
  img.addEventListener("error", () => {
    if (!triedThumbnail && offer.merchant_id && offer.item_id) {
      triedThumbnail = true;
      img.src = "./api/catalog-thumbnail?" + new URLSearchParams({
        mid: offer.merchant_id, item: offer.item_id, source: offer.source,
      });
      return;
    }
    img.remove();
  });
  frame.append(img);
  img.src = offer.image_url;
  return frame;
}

function showOffers(offers) {
  $("offers").replaceChildren();
  if (giftCardsOnly) offers = offers.filter(offer => offer.is_gift_card);
  if (!offers.length) {
    $("offers").textContent = giftCardsOnly
      ? "No gift cards in this category and budget. Try another category or increase the budget."
      : "No matching gifts for this country and budget. Try a different budget, country or occasion.";
    return;
  }
  const slides = [];
  for (const offer of offers) {
    const tile = element("article", "", "tile");
    tile.append(offerPhoto(offer));
    const link = element("a", "View offer", "button");
    link.href = offer.affiliate_url; link.target = "_blank"; link.rel = "noopener noreferrer sponsored";
    tile.append(element("h3", offer.title), element("p", `${offer.price} ${offer.currency} · ${offer.merchant}`));
    if (giftCardsOnly && wishBrowseMode) {
      tile.append(button("＋ Add to wish list", async () => {
        await api("gift-wish", {merchant_id: offer.merchant_id, item_id: offer.item_id, source: offer.source});
        await loadWishList();
        notice("Saved. Open Wish list at the top to see it.");
      }, true));
    } else {
      const actions = element("div", "", "offer-actions");
      actions.append(link);
      if (offer.is_gift_card) actions.append(button("＋ Save to wish list", async () => {
        await api("gift-wish", {merchant_id: offer.merchant_id, item_id: offer.item_id, source: offer.source});
        await loadWishList();
        notice("Saved. Open Wish list at the top to see it.");
      }, true));
      tile.append(actions);
    }
    slides.push(tile);
  }
  if (offers.some(offer => !offer.relevance)) {
    $("offers").append(element("p", "Includes other gift ideas within your budget.", "hint"));
  }
  carousel($("offers"), slides, "gifts");
}

async function loadCatalogOffers() {
  const request = ++catalogRequest;
  const fields = formData($("browse"));
  fields.gift_cards = giftCardsOnly ? "1" : "0";
  $("offers").replaceChildren(element("p", "Finding gifts in your budget…", "loading-label"));
  if (!fields.country) { $("offers").textContent = "No gift catalog is available right now."; return; }
  try {
    const offers = await api("catalog?" + new URLSearchParams(fields));
    if (request === catalogRequest) showOffers(offers);
  } catch (error) {
    if (request === catalogRequest) $("offers").textContent = error.message;
  }
}

function activeGift(id) {
  return giftActivity.find(gift => gift.sender === me?.id && gift.recipient === id && !gift.rakuten_cancelled);
}

function updateGiftAction(action) {
  const gift = activeGift(action.dataset.giftRecipient);
  const bot = action.dataset.botRecipient === "true";
  if (!gift) {
    action.textContent = "Send gift";
    action.classList.remove("secondary");
  } else if (bot && gift.rakuten_signal && !gift.rakuten_cancelled && !gift.recipient_confirmed) {
    action.textContent = "Send gift";
    action.classList.remove("secondary");
  } else {
    action.textContent = gift.recipient_confirmed ? "View gift status" : "View purchase status";
    action.classList.add("secondary");
  }
}

async function openGiftStatus(id) {
  if ($("chat").open) $("chat").close();
  panel("profile");
  $("profile-gift-activity").open = true;
  await loadGifts();
  const target = $("profile-gift-list").querySelector('[data-gift-id="' + Number(id) + '"]');
  if (target instanceof HTMLDetailsElement) target.open = true;
  (target || $("profile-gift-activity")).scrollIntoView({block: "center"});
}

async function browseGiftsFor(person) {
  const existing = activeGift(person.id);
  if (existing) {
    if (person.bot && existing.rakuten_signal && !existing.rakuten_cancelled && !existing.recipient_confirmed) {
      await api("send-bot-gift", {id: existing.id});
      await loadGifts();
      await openChat(person);
      return;
    }
    return openGiftStatus(existing.id);
  }
  if (conversation?.id !== person.id || !$("chat").open) await openChat(person);
  const gifts = $("chat-gift-panel");
  if (gifts.hidden) return;
  gifts.open = true;
  if (person.bot || !$("chat-wishes").querySelector(".wish-card")) await loadChatGiftFeed(person);
  gifts.scrollIntoView({block: "nearest"});
}

async function loadChatGiftFeed(person) {
  const target = $("chat-gift-feed");
  target.hidden = false;
  target.textContent = "Finding gift cards...";
  const fields = formData($("browse"));
  const query = new URLSearchParams({
    occasion: "Just because", country: fields.country || "all",
    budget: fields.budget || "30", gift_cards: "1",
  });
  try {
    const offers = await api("catalog?" + query);
    if (conversation !== person || !$("chat").open) return;
    const slides = offers.filter(offer => offer.is_gift_card).map(offer => {
      const card = element("article", "", "tile");
      card.append(offerPhoto(offer), element("h3", offer.title),
        element("p", offer.price + " " + offer.currency + " · " + offer.merchant),
        button("Continue to checkout", () => recordGift(offer, person)));
      return card;
    });
    if (slides.length) carousel(target, slides, "gift cards");
    else target.textContent = "No gift cards for your current country and budget.";
  } catch (error) {
    if (conversation === person && $("chat").open) target.textContent = error.message;
  }
}

async function browseMyWishes() {
  recipient = null;
  giftCardsOnly = true;
  wishBrowseMode = true;
  $("gift-category-field").hidden = false;
  $("offers-title").textContent = "Choose gift cards you would like";
  $("all-products").hidden = false;
  panel("discover");
  await loadCatalogOffers();
  $("offers").scrollIntoView({behavior: "smooth", block: "start"});
}

async function recordGift(offer, target = recipient) {
  if (!target) { notice("Choose a person in chat first."); return; }
  const popup = window.open("about:blank", "_blank");
  if (popup) {
    popup.document.title = "Opening gift checkout";
    popup.document.body.innerHTML = '<main style="font:16px system-ui;max-width:34rem;margin:15vh auto;padding:2rem;color:#29113b;background:#fff8e8;border:2px solid #29113b;border-radius:1.5rem"><h1>Opening the retailer…</h1><p>Your tracked gift link is being prepared. Checkout will open on the retailer’s website.</p></main>';
  }
  try {
    const result = await api("gift", {recipient: target.id, merchant_id: offer.merchant_id, item_id: offer.item_id, source: offer.source});
    const checkout = new URL(result.open_url, location.href).href;
    if (popup && !popup.closed) {
      try { popup.location.replace(checkout); }
      catch { location.assign(checkout); return; }
    } else {
      notice("Opening the tracked retailer page. Return here to check purchase status.");
      location.assign(checkout);
      return;
    }
    await loadGifts();
    if (conversation?.id === target.id && $("chat").open) {
      await loadChat();
      $("chat-gifts").prepend(element("p", popup
        ? "Tracked gift link opened. Complete checkout with the retailer; reported purchase status and commission will appear here."
        : "Gift saved. The tracked checkout is ready; use Open offer below to continue.", "gift-note"));
    }
  } catch (error) {
    popup?.close();
    notice(error.message);
    if (conversation?.id === target.id && $("chat").open) {
      $("chat-gift-feed").prepend(element("p", error.message, "gift-note"));
    }
  }
}

function renderWishCards(wishes, target, editable = false) {
  target.replaceChildren();
  if (!wishes.length) {
    target.append(element("p", editable ? "No gift cards saved yet." : "No gift wishes shared yet."));
    return;
  }
  for (const wish of wishes) {
    const card = element("article", "", "tile wish-card");
    const image = element("img");
    const fallback = $("wish-icon").src;
    image.alt = "";
    image.loading = "lazy";
    image.addEventListener("error", () => { image.src = fallback; }, {once: true});
    image.src = wish.image_url && /^https:\/\//i.test(wish.image_url) ? wish.image_url : fallback;
    card.append(image);
    card.append(element("h3", wish.title), element("p", `${wish.price} ${wish.currency} · ${wish.merchant}`),
      element("small", wish.category || "Gift card"));
    if (editable) card.append(button("Remove", async () => {
      await api("gift-wish-remove", {merchant_id: wish.merchant_id, item_id: wish.item_id, source: wish.source});
      await loadWishList();
    }, true));
    else if (wish.demo && conversation?.bot) {
      const person = conversation;
      card.append(button("Test gift", async () => {
        await api("test-gift", {recipient: person.id});
        if (conversation === person) await loadChat();
      }, true));
    } else if (conversation && !conversation.bot) {
      const person = conversation;
      card.append(button("Continue to checkout", () => recordGift(wish, person), true));
    }
    target.append(card);
  }
}

async function loadWishList() {
  const wishes = await api("gift-wishes");
  $("wish-count").textContent = `${wishes.length}/5`;
  renderWishCards(wishes, $("wish-list"), true);
}

function renderGiftActivity(gifts, target, participant, empty = "No gifts recorded in this chat yet.", profileContext = false) {
  target.replaceChildren();
  if (!gifts.length) { target.append(element("p", empty)); return; }
  const collapsible = profileContext && gifts.length > 1;
  for (const gift of gifts) {
    const row = element(collapsible ? "details" : "article", "", "tile gift-tracking-card");
    row.dataset.giftId = gift.id;
    const other = participant === gift.sender
      ? {id: gift.recipient, name: gift.recipient_name, bot: Boolean(gift.recipient_is_bot)}
      : {id: gift.sender, name: gift.sender_name, bot: Boolean(gift.sender_is_bot)};
    if (collapsible) {
      const summary = element("summary", "", "gift-tracking-summary");
      summary.append(element("h3", gift.title));
      row.append(summary);
    } else {
      row.append(element("h3", gift.title));
    }
    const content = collapsible ? element("div", "", "gift-tracking-content") : row;
    const peerText = participant === gift.sender ? `For ${gift.recipient_name}` : `From ${gift.sender_name}`;
    if (profileContext) {
      const peerLink = element("a", peerText, "gift-chat-link");
      peerLink.href = "#chat";
      peerLink.addEventListener("click", event => {
        event.preventDefault();
        openChat(other).catch(error => notice(error.message));
      });
      content.append(peerLink);
    } else {
      content.append(element("p", peerText));
    }
    const status = element("ul", "", "gift-status-list");
    status.append(element("li", gift.offer_opened ? "Tracked partner click recorded · retailer opened" : "Click Continue to checkout to open the retailer and record your referral"));
    const rakutenStatus = gift.rakuten_cancelled
      ? "Rakuten reported a cancellation or zero-value adjustment; photo reveal is paused"
      : gift.rakuten_signal
      ? `Rakuten reported a positive transaction${gift.rakuten_order_id ? ` · order ${gift.rakuten_order_id}` : ""}`
      : gift.rakuten_reported && gift.rakuten_is_event === "Y"
        ? "Rakuten reported a preliminary event; waiting for a finalized transaction"
        : gift.rakuten_reported && Number(gift.rakuten_sale_amount) <= 0
          ? "Rakuten reported a zero or cancelled transaction; photos remain locked"
          : "Waiting for a finalized Rakuten transaction";
    status.append(element("li", rakutenStatus));
    if (gift.rakuten_signal && gift.rakuten_commission !== null && gift.rakuten_commission !== undefined && gift.rakuten_commission !== "") {
      status.append(element("li", `Rakuten-reported commission: ${gift.rakuten_commission} ${gift.rakuten_currency || gift.currency || ""}`.trim()));
    }
    status.append(element("li", gift.recipient_confirmed
      ? "Recipient confirmed and consented to the photo reveal"
      : "Waiting for recipient confirmation and photo consent"));
    content.append(status);
    if (gift.open_url && participant === gift.sender && !gift.rakuten_signal && !gift.rakuten_cancelled) {
      const open = element("a", "Open offer", "button secondary");
      open.href = gift.open_url; open.target = "_blank"; open.rel = "noopener noreferrer sponsored"; content.append(open);
    }
    if (participant === gift.recipient && !gift.accepted && gift.offer_opened && gift.rakuten_signal) {
      content.append(button("Confirm gift and share photos 2–4", async () => {
        if (!confirm("Confirm that you received this gift and agree to share photos 2–4?")) return;
        await api("confirm-gift", {id: gift.id, consent: true});
        await loadGifts();
        if (conversation) await loadChat();
      }));
    } else if (gift.recipient_is_bot && participant === gift.sender && gift.rakuten_signal && !gift.rakuten_cancelled && !gift.recipient_confirmed) {
      content.append(button("Send gift", async () => {
        await api("send-bot-gift", {id: gift.id});
        await loadGifts();
        if (conversation?.id === gift.recipient && $("chat").open) await loadChat();
      }));
      content.append(element("p", "Purchase confirmed. Send the gift to reveal a demo photo in chat.", "gift-note"));
    } else if (gift.recipient_is_bot && gift.recipient_confirmed && participant === gift.sender) {
      content.append(element("p", "Gift sent to " + gift.recipient_name + "; a demo photo was shared in chat.", "gift-note"));
    } else if (gift.photos_unlocked && participant === gift.sender) {
      const photos = element("div", "", "photo-grid");
      for (let slot = 1; slot <= 3; slot++) { const img = element("img"); img.src = `./api/gift-photo/${gift.id}/${slot}`; img.alt = `Shared photo ${slot}`; photos.append(img); }
      content.append(element("p", "Both tracking signals received. Photos shared with consent."), photos);
    } else {
      content.append(element("p", gift.accepted ? "Consent saved. Photos unlock after the tracked offer visit and a positive Rakuten transaction." : "Photos stay private until the offer visit, a positive Rakuten transaction and consent are confirmed.", "gift-note"));
    }
    if (collapsible) row.append(content);
    target.append(row);
  }
  target.prepend(element("p", "Checkout opens on the retailer’s site. Nearby tracks the referral click; reported orders and commission appear here when Rakuten sends them.", "gift-note"));
}

async function loadGifts() {
  const active = me;
  const gifts = await api("gifts");
  if (!active || me !== active) return;
  giftActivity = gifts;
  renderGiftActivity(gifts, $("gift-list"), me.id);
  renderGiftActivity(gifts, $("profile-gift-list"), me.id, "No gifts to track yet.", true);
  document.querySelectorAll("[data-gift-recipient]").forEach(updateGiftAction);
}

function supportDate(timestamp) {
  return timestamp ? new Date(timestamp * 1000).toLocaleString() : "";
}

async function loadSupport() {
  const target = $("support-list");
  const openThreads = new Set([...target.querySelectorAll("details[data-thread-id][open]")].map(node => node.dataset.threadId));
  const threads = await api("support");
  target.replaceChildren();
  if (!threads.length) {
    target.append(element("p", "No support conversations yet."));
    return;
  }
  for (const thread of threads) {
    const conversation = document.createElement("details");
    conversation.className = "support-thread";
    conversation.dataset.threadId = thread.id;
    conversation.open = openThreads.has(String(thread.id));
    const summary = element("summary", `${thread.subject} · ${thread.status === "replied" ? "Reply received" : thread.status === "closed" ? "Closed" : "Waiting for support"} · ${supportDate(thread.updated)}`);
    conversation.append(summary);
    for (const message of thread.messages) {
      const item = element("article", "", `support-message${message.sender === "operator" ? " operator" : ""}`);
      item.append(element("small", `${message.sender === "operator" ? "Nearby support" : "You"} · ${supportDate(message.sent)}`));
      item.append(element("p", message.body));
      conversation.append(item);
    }
    const form = document.createElement("form");
    form.className = "support-reply";
    const label = element("label", "Reply");
    const message = document.createElement("textarea");
    message.name = "message"; message.maxLength = 4000; message.rows = 3; message.required = true;
    label.append(message);
    const send = button("Send reply", async () => {
      await api("support-message", {thread_id: thread.id, message: message.value});
      await loadSupport();
      const refreshed = target.querySelector(`details[data-thread-id="${thread.id}"]`);
      if (refreshed) refreshed.open = true;
    });
    form.append(label, send);
    conversation.append(form);
    form.addEventListener("submit", event => { event.preventDefault(); send.click(); });
    target.append(conversation);
  }
}

function shareUrl() {
  const path = location.pathname;
  if (/\/app\/?$/.test(path)) return new URL("../", location.href).href;
  if (path === "/" || path.endsWith("/")) return new URL("./promo/", location.href).href;
  return new URL("../", location.href).href;
}

async function copyShareUrl(url) {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(url);
  const input = document.createElement("textarea");
  input.value = url; input.style.position = "fixed"; input.style.opacity = "0";
  document.body.append(input); input.select();
  const copied = document.execCommand("copy"); input.remove();
  if (!copied) throw new Error("Copy the app link from the address bar to share it.");
}

$("share-app").addEventListener("click", async () => {
  const url = shareUrl();
  const details = {title: "BuyGet Nearby", text: "Pick a plan, meet your people, and find a little spark with BuyGet Nearby.", url};
  const status = $("share-app-status");
  status.textContent = "";
  try {
    if (navigator.share) {
      await navigator.share(details);
      status.textContent = "Thanks for sharing BuyGet Nearby.";
    } else {
      await copyShareUrl(url);
      status.textContent = "App link copied. Share it in your messenger.";
    }
  } catch (error) {
    if (error.name === "AbortError") return;
    status.textContent = error.message || "Sharing is unavailable right now.";
  }
});

$("new-support").addEventListener("click", () => {
  const compose = $("support-compose");
  compose.hidden = !compose.hidden;
  if (!compose.hidden) compose.elements.subject.focus();
});
$("support-section").addEventListener("toggle", () => {
  if ($("support-section").open) loadSupport().catch(error => { $("support-list").textContent = error.message; });
});
$("refresh-support").addEventListener("click", () => loadSupport().catch(error => { $("support-list").textContent = error.message; }));
$("support-compose").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const buttonControl = form.querySelector("button");
  buttonControl.disabled = true;
  try {
    await api("support-message", {subject: form.elements.subject.value, message: form.elements.message.value});
    form.reset(); form.hidden = true;
    await loadSupport();
  } catch (error) {
    $("support-list").prepend(element("p", error.message, "gift-note"));
  } finally { buttonControl.disabled = false; }
});

async function loadChat() {
  if (!conversation) return;
  const active = conversation;
  const query = "?with=" + encodeURIComponent(active.id);
  const [messages, settings, gifts, wishes] = await Promise.all([
    api("messages" + query), api("chat-settings" + query),
    api("gifts" + query),
    api("gift-wishes" + query),
  ]);
  if (conversation !== active) return;
  $("chat-block").hidden = settings.blocked && !settings.own_block;
  $("chat-block").textContent = settings.own_block ? "Unblock" : "Block";
  $("chat-block").dataset.blocked = String(settings.own_block);
  $("send").hidden = settings.blocked;
  $("chat-gift-panel").hidden = settings.blocked;
  $("chat-choose-gift").hidden = Boolean(active.bot);
  $("chat-refresh-gifts").hidden = Boolean(active.bot);
  if (!active.bot && !settings.blocked) {
    recipient = active;
    renderWishCards(wishes, $("chat-wishes"), false);
    renderGiftActivity(gifts, $("chat-gifts"), me.id);
  }
  if (active.bot && !settings.blocked) renderWishCards(wishes, $("chat-wishes"), false);
  if (!settings.blocked) renderGiftActivity(gifts, $("chat-gifts"), me.id);
  $("chat-photo-hint").textContent = settings.blocked ? "This chat is unavailable."
    : active.bot ? "Photos can pop up after every 3–5 messages."
    : settings.mutual ? "Keep chatting. A photo from each of you can pop up every 5–7 messages."
    : "Turn on Chat photo reveals in Profile. Photos pop up once you both have it on and are chatting.";
  $("messages").replaceChildren(...messages.map(item => {
    const bubble = element("div", item.body, item.sender === me.id ? "bubble mine" : "bubble");
    if (active.bot && item.photo) {
      const img = element("img", "", "chat-photo");
      img.src = `./api/demo-photo/${encodeURIComponent(active.id)}/${item.photo}`;
      img.alt = `Photo shared by ${active.name}`;
      bubble.append(element("div", "Photo revealed", "chat-reveal"), img);
    } else if (item.shared_slot != null) {
      const reveal = element("div", "New photos revealed", "chat-reveal");
      const gallery = element("div", "", "photo-grid");
      gallery.append(photo(me.id, item.shared_slot, "Your shared photo"));
      const partnerPhoto = element("img");
      partnerPhoto.src = `./api/chat-photo/${encodeURIComponent(active.id)}/${item.shared_slot}`;
      partnerPhoto.alt = `Photo shared by ${active.name}`;
      gallery.append(partnerPhoto);
      reveal.append(gallery);
      bubble.append(reveal);
    }
    return bubble;
  }));
  $("messages").scrollTop = $("messages").scrollHeight;
}

async function openChat(person) {
  stopTyping();
  conversation = person;
  showTyping(false);
  $("chat-avatar").replaceChildren(portraitFor(person));
  $("chat-title").textContent = person.name;
  $("vibkin-hint").textContent = "";
  syncVibkins();
  $("messages").textContent = "Loading messages…";
  $("chat-photo-hint").textContent = "";
  $("chat-block").hidden = true;
  $("send").hidden = true;
  $("chat-gift-panel").hidden = person.bot;
  $("chat-gift-feed").hidden = true;
  $("chat-gift-feed").replaceChildren();
  $("chat-gift-panel").open = false;
  $("chat-wishes").replaceChildren();
  $("chat-gifts").replaceChildren();
  if (!$("chat").open) $("chat").showModal();
  $("chat").append($("message-toasts"));
  try { await loadChat(); } catch (error) { $("messages").textContent = error.message; }
}

$("chat").addEventListener("close", () => document.querySelector("main").append($("message-toasts")));

$("chat-block").addEventListener("click", async () => {
  if (!conversation) return;
  try {
    await api("chat-block", {recipient: conversation.id, enabled: $("chat-block").dataset.blocked !== "true"});
    await loadChat();
  } catch (error) {
    $("chat-photo-hint").textContent = error.message;
  }
});

submit("chat-photo-preference", async form => {
  await api("chat-photo-preference", {enabled: form.elements.enabled.checked});
  notice("Chat photo preference saved.");
});

function showSignInCode(code) {
  $("new-codes").value = code;
  $("copy-code-status").textContent = "";
  $("codes").showModal();
}

$("copy-code").addEventListener("click", async () => {
  const input = $("new-codes");
  try {
    await navigator.clipboard.writeText(input.value);
    $("copy-code-status").textContent = "Copied";
  } catch {
    input.focus();
    input.select();
    $("copy-code-status").textContent = "Code selected. Choose Copy on your device.";
  }
});

submit("register", async form => {
  const result = await api("register", {...formData(form), adult: form.elements.adult.checked,
    terms_accepted: form.elements.terms.checked});
  resetPrivateUI();
  await start();
  showSignInCode(result.code);
  form.reset();
});
submit("gift-search", async form => {
  const fields = formData(form);
  const result = await api("gift-people", fields);
  const people = Array.isArray(result) ? result : result.people;
  if (fields.search === "givers") people.forEach(person => { person.role = "give"; });
  showPeople("gift-people", people, "No people match this gift preference yet.");
  if (!Array.isArray(result) && result.can_appear === false && fields.role !== "off") {
    notice("You can browse people now. Add 10 photos to appear in gift search.");
  }
  $("gift-people").scrollIntoView({behavior: "smooth", block: "nearest"});
});
async function signIn(form) {
  const result = await api("login", formData(form));
  resetPrivateUI();
  await start();
  form.reset();
  if (result.code) showSignInCode(result.code);
}
submit("login", signIn);
submit("legacy-login", signIn);
$("codes").addEventListener("close", () => { $("new-codes").value = ""; });
const changeCodeDialog = $("change-code-dialog");
const changeCodeError = $("change-code-error");
$("open-change-code").addEventListener("click", () => changeCodeDialog.showModal());
$("cancel-change-code").addEventListener("click", () => changeCodeDialog.close());
changeCodeDialog.addEventListener("close", () => {
  $("change").reset();
  changeCodeError.hidden = true;
  changeCodeError.textContent = "";
});
submit("change", async form => {
  const save = form.querySelector('[type="submit"]');
  if (save.disabled) return;
  save.disabled = true;
  changeCodeError.hidden = true;
  try {
    const result = await api("change-code", formData(form));
    changeCodeDialog.close();
    notice("Your access code was changed.");
    showSignInCode(result.code);
  } catch (error) {
    changeCodeError.textContent = error.message;
    changeCodeError.hidden = false;
  } finally {
    save.disabled = false;
  }
});
submit("browse", async form => {
  resetProductFeed();
  const fields = formData(form);
  const join = form.elements.join.checked;
  $("plan-people").hidden = !join;
  $("offers").replaceChildren(element("p", "Finding gifts in your budget…", "loading-label"));
  $("people").replaceChildren(...(join ? [element("p", "Checking who’s up for it…", "loading-label")] : []));
  await Promise.all([
    loadCatalogOffers()
      .catch(error => { $("offers").textContent = error.message; }),
    api("occasion", {occasion: fields.occasion, join})
      .then(people => showPeople("people", people, join ? "Nobody has chosen this plan in the past 15 minutes." : ""))
      .catch(error => { $("people").textContent = error.message; }),
  ]);
});
$("chat-choose-gift").addEventListener("click", () => {
  if (!conversation || conversation.bot) return;
  const target = conversation;
  loadChatGiftFeed(target);
});
$("chat-refresh-gifts").addEventListener("click", () => loadChat().catch(error => { $("chat-gifts").textContent = error.message; }));
$("browse-wishes").addEventListener("click", browseMyWishes);
function resetProductFeed() {
  giftCardsOnly = false;
  wishBrowseMode = false;
  $("gift-category-field").hidden = true;
  $("offers-title").textContent = "Picks for you";
  $("all-products").hidden = true;
}

async function browseAllProducts() {
  resetProductFeed();
  $("offers-title").textContent = "All products";
  await loadCatalogOffers();
  $("offers").scrollIntoView({behavior: "smooth", block: "start"});
}
$("all-products").addEventListener("click", browseAllProducts);
$("occasion").addEventListener("change", browseAllProducts);
$("gift-category").addEventListener("change", () => loadCatalogOffers().catch(error => { $("offers").textContent = error.message; }));
submit("dream-form", async form => {
  await api("dream", {dream: form.elements.dream.value, share: form.elements.share.checked});
  form.reset();
  $("dream-count").textContent = "0 / 400";
  await loadDreamDiary();
  notice("Dream saved.");
});
let pendingChat = null;
let typingTimer;
let lastTypingPing = 0;
let typingPeer = null;

function showTyping(typing) {
  $("chat-typing").hidden = !typing;
}

function stopTyping() {
  clearTimeout(typingTimer);
  if (typingPeer) api("chat-typing", {recipient: typingPeer, typing: false}).catch(() => {});
  typingPeer = null;
  lastTypingPing = 0;
}

const messageField = $("send").elements.message;
messageField.addEventListener("input", () => {
  if (!conversation || conversation.bot || !messageField.value.trim()) {
    stopTyping();
    return;
  }
  if (Date.now() - lastTypingPing >= 1200) {
    typingPeer = conversation.id;
    lastTypingPing = Date.now();
    api("chat-typing", {recipient: typingPeer, typing: true}).catch(() => {});
  }
  clearTimeout(typingTimer);
  typingTimer = setTimeout(stopTyping, 2800);
});
$("chat").addEventListener("close", () => { stopTyping(); showTyping(false); });
setInterval(async () => {
  const active = conversation;
  if (!active || active.bot || !$("chat").open) return;
  try {
    const status = await api("chat-typing?with=" + encodeURIComponent(active.id));
    if (conversation === active && $("chat").open) showTyping(status.typing);
  } catch {
    if (conversation === active && $("chat").open) showTyping(false);
  }
}, 1150);

submit("send", async form => {
  const active = conversation;
  if (!active || pendingChat) return;
  const body = form.elements.message.value;
  stopTyping();
  pendingChat = active;
  const send = form.querySelector("button");
  send.disabled = true;
  if (active.bot) showTyping(true);
  try {
    await api("message", {recipient: active.id, body});
    if (conversation === active && $("chat").open) {
      if (form.elements.message.value === body) form.reset();
      await loadChat();
    }
  } catch (error) {
    if (conversation === active && $("chat").open) $("messages").append(element("p", error.message));
  } finally {
    pendingChat = null;
    send.disabled = false;
    if (conversation === active && active.bot) showTyping(false);
  }
});

for (const tab of document.querySelectorAll("[data-panel]")) tab.addEventListener("click", () => {
  panel(tab.dataset.panel);
  if (tab.dataset.panel === "discover") browseAllProducts();
});
for (const control of document.querySelectorAll("[data-jump-panel]")) control.addEventListener("click", () => {
  panel(control.dataset.jumpPanel);
  if (control.dataset.jumpPanel === "discover") browseAllProducts();
  window.scrollTo(0, 0);
});
async function loadDreamDiary() {
  const active = me;
  const entries = await api("dreams");
  if (active !== me) return;
  const list = $("dream-journal");
  list.replaceChildren();
  $("match-all-dreams").disabled = !entries.length;
  if (!entries.length) list.textContent = "Your first dream goes here.";
  for (const entry of entries) {
    const article = element("article", "", "tile dream-entry");
    article.append(element("small", new Date(entry.created * 1000).toLocaleDateString()),
      element("p", entry.story),
      element("small", entry.shared ? "Included in other people’s matches" : "Private diary entry"));
    const feedback = element("p", "", "dream-visibility-feedback");
    feedback.setAttribute("role", "status");
    const actions = element("div", "", "dream-actions");
    actions.append(button("Match dream", () => loadDreamMatches(entry.id)),
      button(entry.shared ? "Keep private" : "Include in matching", async () => {
        try {
          await api("dream-visibility", {entry: entry.id, share: !entry.shared});
          await loadDreamDiary();
          notice(entry.shared ? "Dream set to private." : "Dream included in other people's matches.");
        } catch (error) {
          feedback.textContent = error.message;
        }
      }, true));
    const remove = button("\u00d7", async () => {
      if (!window.confirm("Delete this dream from your diary? This cannot be undone.")) return;
      await api("dream-delete", {entry: entry.id});
      dreamRequest++;
      $("dream-list").textContent = "Choose one dream or match your entire diary.";
      await loadDreamDiary();
      notice("Dream deleted.");
    }, true);
    remove.classList.add("dream-remove");
    remove.setAttribute("aria-label", "Delete dream");
    article.prepend(remove);
    article.append(actions, feedback);
    list.append(article);
  }
}
async function loadDreamMatches(entry = null) {
  const request = ++dreamRequest;
  $("dream-list").replaceChildren(element("p", "Looking for shared dream themes…", "loading-label"));
  try {
    const people = await api("dream-matches", {entry});
    if (request === dreamRequest) showPeople("dream-list", people, "No shared themes yet.");
  } catch (error) {
    if (request === dreamRequest) $("dream-list").textContent = error.message;
  }
}
$("match-all-dreams").addEventListener("click", () => loadDreamMatches());
$("dream-form").elements.dream.addEventListener("input", event => {
  $("dream-count").textContent = `${Array.from(event.target.value).length} / 400`;
});
$("refresh-chat").addEventListener("click", () => loadChat().catch(error => { $("messages").append(element("p", error.message)); }));
$("refresh-profile-gifts").addEventListener("click", () => loadGifts().catch(error => notice(error.message)));
$("refresh-gifts").addEventListener("click", () => loadGifts().catch(error => notice(error.message)));
$("logout").addEventListener("click", async () => {
  try {
    await api("logout", {});
    me = null;
    resetPrivateUI();
    $("member").hidden = true;
    $("auth").hidden = false;
    notice("");
  } catch (error) { notice(error.message); }
});

let installPrompt;
function showInstallHelp() {
  if (location.hash === "#install") {
    notice(installPrompt ? "Tap Install app to add Nearby to your home screen."
      : "On Android, open Chrome’s menu and choose Install app or Add to Home screen. On iPhone, use Share → Add to Home Screen in Safari.");
  }
}
window.addEventListener("beforeinstallprompt", event => {
  event.preventDefault(); installPrompt = event; $("install").hidden = false;
  showInstallHelp();
});
$("install").addEventListener("click", async () => {
  if (installPrompt) await installPrompt.prompt();
  installPrompt = null; $("install").hidden = true;
});
window.addEventListener("hashchange", showInstallHelp);
showInstallHelp();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("./sw.js").catch(() => {});
api("config").then(config => {
  $("invite-field").hidden = !config.invite_required;
  $("invite-field").querySelector("input").required = config.invite_required;
}).catch(() => {});
start().catch(() => {});

function vibkinLink() {
  const badge = element("button", "Vibkin", "vibkin-badge vibkin-link");
  badge.type = "button";
  badge.setAttribute("aria-label", "Open My Vibkins");
  badge.setAttribute("aria-haspopup", "dialog");
  badge.addEventListener("click", () => document.querySelector("#quick-lists [data-open-vibkins]").click());
  return badge;
}

function vibkinsKey() {
  return "nearby-vibkins:" + me.id;
}

function savedVibkins() {
  if (!me) return [];
  try { return JSON.parse(localStorage.getItem(vibkinsKey())) || []; }
  catch { return []; }
}

function isVibkin(id) {
  return savedVibkins().some(person => person.id === id);
}

function syncVibkins() {
  for (const badge of document.querySelectorAll("[data-vibkin-id]")) {
    badge.hidden = !isVibkin(badge.dataset.vibkinId);
  }
  if (!conversation) return;
  const saved = isVibkin(conversation.id);
  $("save-vibkin").textContent = saved ? "Remove from Vibkins" : "Add to Vibkins";
  $("save-vibkin").setAttribute("aria-pressed", String(saved));
  $("chat-title").querySelector(".vibkin-badge")?.remove();
  if (saved) $("chat-title").append(" ", vibkinLink());
}

$("save-vibkin").addEventListener("click", () => {
  if (!conversation || !me) return;
  const {id, name, bot, group, slot} = conversation;
  const saved = isVibkin(id);
  const people = savedVibkins().filter(person => person.id !== id);
  if (!saved) people.push({id, name, bot, group, slot});
  try {
    localStorage.setItem(vibkinsKey(), JSON.stringify(people));
    syncVibkins();
    $("vibkin-hint").textContent = saved ? "Removed from Vibkins." : "Saved. Open Vibkins at the top or in Profile.";
  } catch {
    $("vibkin-hint").textContent = "Could not save on this device.";
  }
});

for (const trigger of document.querySelectorAll("[data-open-vibkins]")) {
  trigger.addEventListener("click", async () => {
    const active = me;
    $("vibkins-list").replaceChildren();
    $("vibkins").showModal();
    const people = savedVibkins();
    if (!people.length) $("vibkins-list").textContent = "No Vibkins yet. Add someone from a chat.";
    const companions = people.some(person => person.bot && !Number.isInteger(person.slot))
      ? await api("demo-people").catch(() => []) : [];
    if (me !== active || !$("vibkins").open) return;
    for (const saved of people) {
      const person = companions.find(companion => companion.id === saved.id) || saved;
      const avatar = person.bot && !Number.isInteger(person.slot)
        ? element("span", "", "bot-portrait") : portraitFor(person);
      const row = element("div", "", "person");
      row.append(avatar, element("strong", person.name), element("small", "Vibkin", "vibkin-badge"),
        button("Chat", () => {
          $("vibkins").close();
          return openChat(person);
        }, true));
      $("vibkins-list").append(row);
    }
  });
}

$("open-wishes").addEventListener("click", () => {
  panel("gifts");
  $("wish-section").scrollIntoView({block: "start"});
});
