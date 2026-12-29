"""queue.json'daki sırası gelen ilk videoyu YouTube'a yükler (her çalışmada en fazla bir video)."""
import datetime as dt, json, os, sys, urllib.error, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3"


def call(url, data=None, headers=None, method=None, raw=False, empty_on_404=False):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r if raw else json.load(r)
    except urllib.error.HTTPError as e:
        if empty_on_404 and e.code == 404:  # hiç video yoksa liste 404 döner
            return {}
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:600]}")


def next_item(queue, done, now):
    limit = now + dt.timedelta(minutes=20)  # zamanlayıcı birkaç dakika erken başlatılıyor
    due = [i for i in queue if i["id"] not in done and dt.datetime.fromisoformat(i["at"]) <= limit]
    return min(due, key=lambda i: dt.datetime.fromisoformat(i["at"])) if due else None


def main():
    queue = json.load(open("queue.json", encoding="utf-8"))
    done = json.load(open("state.json", encoding="utf-8"))
    item = next_item(queue, done, dt.datetime.now(dt.timezone.utc))
    if not item:
        return print("Sırası gelen video yok.")
    keys = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    if not all(os.environ.get(k) for k in keys):
        return print("YouTube anahtarları henüz eklenmemiş, yükleme yapılmadı.")
    cid, secret, refresh = (os.environ[k].strip() for k in keys)
    token = call("https://oauth2.googleapis.com/token", urllib.parse.urlencode(
        {"client_id": cid, "client_secret": secret, "refresh_token": refresh,
         "grant_type": "refresh_token"}).encode())["access_token"]
    auth = {"Authorization": f"Bearer {token}"}

    # Aynı başlık kanalda varsa (ör. elle yüklendiyse) tekrar yükleme.
    channel = call(f"{API}/channels?part=contentDetails&mine=true", headers=auth)
    uploads = channel["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    existing = call(f"{API}/playlistItems?part=snippet&maxResults=50&playlistId={uploads}",
                    headers=auth, empty_on_404=True).get("items", [])
    video_id = next((v["snippet"]["resourceId"]["videoId"] for v in existing
                     if v["snippet"]["title"] == item["title"]), None)

    if video_id:
        print("Kanalda zaten var:", video_id)
    else:
        with open(item["file"], "rb") as f:
            video = f.read()
        meta = {"snippet": {"title": item["title"], "description": item["description"], "tags": item["tags"],
                            "categoryId": "27", "defaultLanguage": "tr", "defaultAudioLanguage": "tr"},
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": True}}
        start = call("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                     json.dumps(meta).encode(), raw=True,
                     headers={**auth, "Content-Type": "application/json; charset=UTF-8",
                              "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(video))})
        result = call(start.headers["Location"], video, {**auth, "Content-Type": "video/mp4"}, "PUT")
        video_id = result["id"]
        print("Yüklendi:", video_id, result["status"]["privacyStatus"])

    done[item["id"]] = {"videoId": video_id, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    with open("state.json", "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
