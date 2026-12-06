# BuyGet Nearby

Standalone local PWA prototype. Run `python -B server.py` in this folder and open
`http://127.0.0.1:8871/`. No additional Python packages are required.

- The local user database is created under `.nearby/`. Member codes identify accounts.
  Access codes are generated once, stored as salted hashes, and can be changed in Profile.
- Discover is the hub for plans, dreams and gifts. A complete profile needs ten photos.
  The first photo is public within Nearby after profile completion. Gifts share copies
  of photos 2–4 after the recipient confirms receipt and consents. The other photos stay private.
- The catalog is read-only and uses the existing Rakuten storefront view and affiliate
  links. Set `NEARBY_CATALOG_DB` to the existing shared catalog location if needed.
  The BuyGet admin remains the only place to import feeds. The local prototype sees the
  local catalog unless pointed at a different local database file.
- Gifts use an internal offer-open redirect and accept Rakuten Events API postbacks
  matched with the click's `u1` value. A preliminary `is_event=Y` is shown but does not
  unlock photos; a positive `is_event=N` transaction is the strongest available order
  signal. The recipient must also confirm receipt and consent before photos 2–4 unlock.
  Rakuten events are directional and can later be adjusted or cancelled; there is no
  separate checkout-start event in this signal.
- Chat and gifts can be refreshed manually. Plan matching shows members who opted in
  for the same occasion in the last 15 minutes. Dream matching compares words locally
  and exposes only shared keywords.
- Virtual companions are explicitly labeled. They reply using local rules and may offer
  three extra demo photos, one every 3–5 new messages after opening the previous photo.
  They can receive a tracked gift after purchase confirmation; the separate free Test gift
  control is reserved for debugging.

The phone trial is deployed separately at `/buyget/nearby/`. The PWA and its install
manifest live under `/buyget/nearby/app/`. The production instance requires an invite
to register. The `deploy-nearby.sh` script switches Nearby releases while retaining
the separate user database and trial configuration.

`design-candy-current.png` is the approved visual reference. The prototype implements
the English navigation and colors. Discover, Gifts, Dreams and Profile use the previously
approved Nearby illustrations, with round profile photos and a responsive crop.
