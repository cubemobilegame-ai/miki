#!/usr/bin/env python3
"""App Store Connect: opisy w 50 jezykach, zrzuty, kategoria, wiek, cena, dostepnosc, podpiecie buildu. Niczego nie wysyla do recenzji.  sklep.py KEY.p8 [co,...]"""
import os, sys, json, time, base64, hashlib, subprocess, urllib.request, urllib.error, pathlib

ISS, KID, P8 = os.environ["ASC_ISSUER_ID"], os.environ["ASC_KEY_ID"], sys.argv[1]
BID, NAME = "com.cubemobilegames.miki", "Mr Micky"
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")

def der_to_raw(sig):
    i = 2 if sig[1] < 0x80 else 2 + (sig[1] & 0x7f); out = b""
    for _ in range(2):
        ln = sig[i + 1]; v = sig[i + 2:i + 2 + ln]; i += 2 + ln; out += v.lstrip(b"\x00").rjust(32, b"\x00")
    return out

_tok = [None, 0]
def jwt():
    if _tok[0] and time.time() < _tok[1] - 60: return _tok[0]
    h = b64(json.dumps({"alg": "ES256", "kid": KID, "typ": "JWT"}).encode()); n = int(time.time())
    p = b64(json.dumps({"iss": ISS, "iat": n, "exp": n + 1100, "aud": "appstoreconnect-v1"}).encode())
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", P8], input=h + b"." + p, capture_output=True, check=True).stdout
    _tok[0] = (h + b"." + p + b"." + b64(der_to_raw(sig))).decode(); _tok[1] = n + 1100
    return _tok[0]

def api(method, path, body=None):
    url = path if path.startswith("http") else "https://api.appstoreconnect.apple.com" + path
    r = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Authorization": "Bearer " + jwt(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as f:
            t = f.read(); return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:
        return {"_err": e.code, "_body": e.read().decode()[:700]}


from concurrent.futures import ThreadPoolExecutor
ROOT = pathlib.Path(__file__).resolve().parent.parent
T = json.loads((ROOT / "sklep/ios/opisy.json").read_text()); CO = set((sys.argv[2] if len(sys.argv) > 2 else "tekst,dane,zrzuty,build").split(","))
WWW = "https://cube-mobile-games.web.app"; BLEDY = []
_api = api
def api(m, p, b=None):                       # ponawia przy limitach i chwilowych bledach Apple
    for i in range(6):
        try: r = _api(m, p, b)
        except Exception as e: r = {"_err": 599, "_body": str(e)[:200]}
        if r.get("_err") not in (429, 500, 502, 503, 504, 599): return r
        time.sleep(5 * (i + 1))
    return r
def ok(co, r):
    if "_err" in r: BLEDY.append(co); print(f"BLAD {co}: {r['_err']} {r['_body'][:420]}")
    else: print("ok  ", co)
    return "_err" not in r
def rel(t, i): return {"data": {"type": t, "id": i}}

app = [x for x in api("GET", f"/v1/apps?filter[bundleId]={BID}").get("data", []) if x["attributes"]["bundleId"] == BID][0]; APP = app["id"]
print("Aplikacja:", app["attributes"]["name"], "| jezyk glowny:", app["attributes"]["primaryLocale"]); GL = app["attributes"]["primaryLocale"]
if "notatka" in CO:                        # tylko pole Notes dla recenzenta; danych kontaktowych nie rusza ani nie wypisuje
    W = api("GET", f"/v1/apps/{APP}/appStoreVersions?filter[platform]=IOS&limit=5").get("data", [])
    for v in W: print("Wersja:", v["attributes"]["versionString"], v["attributes"]["appStoreState"], v["attributes"].get("appVersionState"))
    rd = api("GET", f"/v1/appStoreVersions/{W[0]['id']}/appStoreReviewDetail").get("data")
    if not rd: print("BRAK sekcji kontaktowej"); sys.exit(1)
    ok("pole Notes", api("PATCH", f"/v1/appStoreReviewDetails/{rd['id']}", {"data": {"type": "appStoreReviewDetails", "id": rd["id"], "attributes": {"notes": (ROOT / "sklep/ios/notatka.txt").read_text().strip()}}}))
    d = api("GET", f"/v1/builds?filter[app]={APP}&sort=-uploadedDate&limit=1").get("data") or []; print("build:", [x["attributes"]["version"] for x in d]); sys.exit(1 if BLEDY else 0)
ver = next((v for v in api("GET", f"/v1/apps/{APP}/appStoreVersions?filter[platform]=IOS&limit=20").get("data", []) if v["attributes"]["appStoreState"] in ("PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY")), None)
if not ver:
    r = api("POST", "/v1/appStoreVersions", {"data": {"type": "appStoreVersions", "attributes": {"platform": "IOS", "versionString": "1.0.0"}, "relationships": {"app": rel("apps", APP)}}}); ok("nowa wersja", r); ver = r["data"]
VID = ver["id"]; print("Wersja:", ver["attributes"]["versionString"], ver["attributes"]["appStoreState"])
info = next(i for i in api("GET", f"/v1/apps/{APP}/appInfos")["data"] if i["attributes"].get("appStoreState") not in ("READY_FOR_SALE", "REPLACED_WITH_NEW_INFO")); IID = info["id"]
il = {x["attributes"]["locale"]: x for x in api("GET", f"/v1/appInfos/{IID}/appInfoLocalizations?limit=100").get("data", [])}
vl = {x["attributes"]["locale"]: x for x in api("GET", f"/v1/appStoreVersions/{VID}/appStoreVersionLocalizations?limit=100").get("data", [])}

if "tekst" in CO:
    GLN = il[GL]["attributes"].get("name") if GL in il else None; print("Nazwa wpisana przez wlasciciela:", GLN)
    for loc, t in T.items():
        pp = WWW + ("/privacy-policies.html" if loc == "pl" else "/en/privacy-policies.html")
        a = {"subtitle": t["subtitle"], "privacyPolicyUrl": pp}
        if loc in il and il[loc]["attributes"].get("name"): r = api("PATCH", f"/v1/appInfoLocalizations/{il[loc]['id']}", {"data": {"type": "appInfoLocalizations", "id": il[loc]["id"], "attributes": a}})
        else:
            for nm in (t["name"], GLN):      # gdy nazwa po swojemu jest zajeta, wpisz glowna
                r = api("POST", "/v1/appInfoLocalizations", {"data": {"type": "appInfoLocalizations", "attributes": dict(a, locale=loc, name=nm), "relationships": {"appInfo": rel("appInfos", IID)}}})
                if "_err" not in r: break
                print("   nazwa", loc, nm, r["_err"], r["_body"][:260].replace("\n", " "))
        ok("nazwa i podtytul " + loc, r)
    vl = {x["attributes"]["locale"]: x for x in api("GET", f"/v1/appStoreVersions/{VID}/appStoreVersionLocalizations?limit=100").get("data", [])}
    for loc, t in T.items():
        a = {"description": t["desc"], "keywords": t["keywords"], "promotionalText": t["promo"], "supportUrl": WWW + "/", "marketingUrl": WWW + "/"}
        if loc in vl: r = api("PATCH", f"/v1/appStoreVersionLocalizations/{vl[loc]['id']}", {"data": {"type": "appStoreVersionLocalizations", "id": vl[loc]["id"], "attributes": a}})
        else:
            r = api("POST", "/v1/appStoreVersionLocalizations", {"data": {"type": "appStoreVersionLocalizations", "attributes": dict(a, locale=loc), "relationships": {"appStoreVersion": rel("appStoreVersions", VID)}}})
            if "_err" not in r: vl[loc] = r["data"]
        ok("opis " + loc, r)

if "dane" in CO:
    ok("copyright", api("PATCH", f"/v1/appStoreVersions/{VID}", {"data": {"type": "appStoreVersions", "id": VID, "attributes": {"copyright": f"{time.gmtime().tm_year} Cube Mobile Games"}}}))
    ok("kategoria Gry: RPG, Przygodowe", api("PATCH", f"/v1/appInfos/{IID}", {"data": {"type": "appInfos", "id": IID, "relationships": {"primaryCategory": rel("appCategories", "GAMES"), "primarySubcategoryOne": rel("appCategories", "GAMES_ROLE_PLAYING"), "primarySubcategoryTwo": rel("appCategories", "GAMES_ADVENTURE")}}}))
    ok("prawa do tresci: tylko wlasne", api("PATCH", f"/v1/apps/{APP}", {"data": {"type": "apps", "id": APP, "attributes": {"contentRightsDeclaration": "DOES_NOT_USE_THIRD_PARTY_CONTENT"}}}))
    ad = api("GET", f"/v1/appInfos/{IID}/ageRatingDeclaration")["data"]; cur = ad["attributes"]
    # walki szabla i rewolwerem przez cala gre = czesto; reszty w grze nie ma
    a = {k: "NONE" for k in ("alcoholTobaccoOrDrugUseOrReferences", "contests", "gamblingSimulated", "medicalOrTreatmentInformation", "profanityOrCrudeHumor", "sexualContentGraphicAndNudity", "sexualContentOrNudity", "horrorOrFearThemes", "matureOrSuggestiveThemes", "violenceRealistic", "violenceRealisticProlongedGraphicOrSadistic")}
    a.update({k: False for k in ("gambling", "unrestrictedWebAccess", "lootBox", "messagingAndChat", "userGeneratedContent", "parentalControls", "ageAssurance", "healthOrWellnessTopics", "socialMedia", "socialMediaAgeRestricted", "datingAndRelationships", "sharedLocation")}); a["advertising"] = True
    a = {k: v for k, v in a.items() if k in cur}; U = f"/v1/ageRatingDeclarations/{ad['id']}"
    def age(x): return api("PATCH", U, {"data": {"type": "ageRatingDeclarations", "id": ad["id"], "attributes": x}})
    done = False
    for f in ("FREQUENT", "FREQUENT_OR_INTENSE"):
        r = age(dict(a, violenceCartoonOrFantasy=f, gunsOrOtherWeapons=f))
        if "_err" not in r: done = True; break
        print("  wiek", f, r["_body"][:300])
    ok("ankieta wiekowa", r)
    cur = api("GET", f"/v1/appInfos/{IID}/ageRatingDeclaration")["data"]["attributes"]; print("   puste pola ankiety:", [k for k, v in cur.items() if v is None])
    print("   wynik:", {k: v for k, v in api("GET", f"/v1/appInfos/{IID}")["data"]["attributes"].items() if "ge" in k.lower()})
    rd = api("GET", f"/v1/appStoreVersions/{VID}/appStoreReviewDetail"); a = {"contactEmail": "cubemobilegame@gmail.com", "demoAccountRequired": False, "notes": "Single-player offline pixel RPG. No login, no in-app purchases. Ads by Google AdMob (banner, interstitial, optional rewarded). The game is in English and Polish and follows the device language; it can be changed in Options."}
    if rd.get("data"): r = api("PATCH", f"/v1/appStoreReviewDetails/{rd['data']['id']}", {"data": {"type": "appStoreReviewDetails", "id": rd["data"]["id"], "attributes": a}})
    else: r = api("POST", "/v1/appStoreReviewDetails", {"data": {"type": "appStoreReviewDetails", "attributes": a, "relationships": {"appStoreVersion": rel("appStoreVersions", VID)}}})
    if r.get("_err") == 409 and "contactFirstName" in r["_body"]: print("DO UZUPELNIENIA przez wlasciciela: imie, nazwisko i telefon do kontaktu dla recenzenta")
    else: ok("uwagi i e-mail dla recenzenta", r)
    ps = api("GET", f"/v1/apps/{APP}/appPriceSchedule?include=manualPrices")
    if ps.get("included"): print("ok   cena juz ustawiona")
    else:
        pp = [x for x in api("GET", f"/v1/apps/{APP}/appPricePoints?filter[territory]=USA&limit=200").get("data", []) if float(x["attributes"]["customerPrice"]) == 0]
        ok("cena: za darmo", api("POST", "/v1/appPriceSchedules", {"data": {"type": "appPriceSchedules", "relationships": {"app": rel("apps", APP), "baseTerritory": rel("territories", "USA"), "manualPrices": {"data": [{"type": "appPrices", "id": "${p}"}]}}},
            "included": [{"type": "appPrices", "id": "${p}", "attributes": {"startDate": None}, "relationships": {"appPricePoint": rel("appPricePoints", pp[0]["id"])}}]}))
    av = api("GET", f"/v1/apps/{APP}/appAvailabilityV2")
    if av.get("data"): print("ok   dostepnosc w krajach juz ustawiona")
    else:
        te = [x["id"] for x in api("GET", "/v1/territories?limit=200")["data"]]
        ok(f"dostepnosc: {len(te)} krajow", api("POST", "/v2/appAvailabilities", {"data": {"type": "appAvailabilities", "attributes": {"availableInNewTerritories": True}, "relationships": {"app": rel("apps", APP), "territoryAvailabilities": {"data": [{"type": "territoryAvailabilities", "id": "${%s}" % t} for t in te]}}},
            "included": [{"type": "territoryAvailabilities", "id": "${%s}" % t, "attributes": {"available": True}, "relationships": {"territory": rel("territories", t)}} for t in te]}))

if "zrzuty" in CO:
    def zestaw(z):
        loc, typ, pref = z; files = sorted((ROOT / "sklep/ios" / ("pl" if loc == "pl" else "en-US")).glob(pref + "_*.png")); L = vl[loc]["id"]
        md = [hashlib.md5(f.read_bytes()).hexdigest() for f in files]
        s = next((x for x in api("GET", f"/v1/appStoreVersionLocalizations/{L}/appScreenshotSets").get("data", []) if x["attributes"]["screenshotDisplayType"] == typ), None)
        if s:
            old = api("GET", f"/v1/appScreenshotSets/{s['id']}/appScreenshots").get("data", [])
            if [o["attributes"].get("sourceFileChecksum") for o in old] == md and all((o["attributes"].get("assetDeliveryState") or {}).get("state") in ("COMPLETE", "UPLOAD_COMPLETE") for o in old): return z, {}
            for o in old: api("DELETE", f"/v1/appScreenshots/{o['id']}")
        else:
            s = api("POST", "/v1/appScreenshotSets", {"data": {"type": "appScreenshotSets", "attributes": {"screenshotDisplayType": typ}, "relationships": {"appStoreVersionLocalization": rel("appStoreVersionLocalizations", L)}}})
            if "_err" in s: return z, s
            s = s["data"]
        for f, m in zip(files, md):
            b = f.read_bytes(); r = api("POST", "/v1/appScreenshots", {"data": {"type": "appScreenshots", "attributes": {"fileName": f.name, "fileSize": len(b)}, "relationships": {"appScreenshotSet": rel("appScreenshotSets", s["id"])}}})
            if "_err" in r: return z, r
            for op in r["data"]["attributes"]["uploadOperations"]:
                for i in range(4):
                    try: urllib.request.urlopen(urllib.request.Request(op["url"], data=b[op["offset"]:op["offset"] + op["length"]], method=op["method"], headers={h["name"]: h["value"] for h in op["requestHeaders"]}), timeout=120).read(); break
                    except Exception as e:
                        if i == 3: return z, {"_err": 0, "_body": str(e)}
                        time.sleep(4)
            r = api("PATCH", f"/v1/appScreenshots/{r['data']['id']}", {"data": {"type": "appScreenshots", "id": r["data"]["id"], "attributes": {"uploaded": True, "sourceFileChecksum": m}}})
            if "_err" in r: return z, r
        return z, {}
    jwt(); Z = [(l, t, p) for l in vl for t, p in (("APP_IPHONE_67", "iphone"), ("APP_IPAD_PRO_3GEN_129", "ipad"))]
    with ThreadPoolExecutor(6) as ex:
        for z, r in ex.map(zestaw, Z): ok(f"zrzuty {z[0]} {z[2]}", r)
    time.sleep(60); zle = 0; n = 0
    for l in vl:
        for s in api("GET", f"/v1/appStoreVersionLocalizations/{vl[l]['id']}/appScreenshotSets").get("data", []):
            for o in api("GET", f"/v1/appScreenshotSets/{s['id']}/appScreenshots").get("data", []):
                st = o["attributes"].get("assetDeliveryState") or {}; n += 1
                if st.get("state") == "FAILED": zle += 1; print("BLAD zrzut", l, o["attributes"]["fileName"], st.get("errors"))
    print("zrzutow w App Store Connect:", n, "odrzuconych:", zle)

if "build" in CO:
    for i in range(50):
        d = api("GET", f"/v1/builds?filter[app]={APP}&sort=-uploadedDate&limit=1").get("data") or []
        st = d[0]["attributes"]["processingState"] if d else "brak"; print("build:", d[0]["attributes"]["version"] if d else "-", st)
        if st in ("VALID", "FAILED", "INVALID"): break
        time.sleep(30)
    if st == "VALID":
        if d[0]["attributes"].get("usesNonExemptEncryption") is None: ok("szyfrowanie: brak", api("PATCH", f"/v1/builds/{d[0]['id']}", {"data": {"type": "builds", "id": d[0]["id"], "attributes": {"usesNonExemptEncryption": False}}}))
        ok("build podpiety do wersji", api("PATCH", f"/v1/appStoreVersions/{VID}/relationships/build", rel("builds", d[0]["id"])))
    else: BLEDY.append("build")
print("KONIEC, bledow:", len(BLEDY), BLEDY); sys.exit(1 if BLEDY else 0)
